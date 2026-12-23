from datetime import time, timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    biometric_code = fields.Char(
        string='Biometric ID', copy=False, index='btree_not_null',
        groups='hr.group_hr_user,hr_attendance.group_hr_attendance_user',
        help='The user ID (PIN) of the employee on the biometric devices.')
    biometric_user_ids = fields.One2many('hr.biometric.device.user', 'employee_id', string='Biometric Devices',
                                         groups='hr.group_hr_user,hr_attendance.group_hr_attendance_user')

    @api.constrains('biometric_code', 'company_id')
    def _check_biometric_code(self):
        for employee in self.filtered('biometric_code'):
            if self.sudo().search_count([('biometric_code', '=', employee.biometric_code),
                                         ('company_id', '=', employee.company_id.id),
                                         ('id', '!=', employee.id)], limit=1):
                raise ValidationError(_('The biometric ID %(code)s is already given to another employee '
                                                 'of %(company)s.', code=employee.biometric_code,
                                                 company=employee.company_id.name))

    @api.model_create_multi
    def create(self, vals_list):
        employees = super().create(vals_list)
        employees.filtered('biometric_code')._link_biometric_users()
        return employees

    def write(self, vals):
        result = super().write(vals)
        if vals.get('biometric_code'):
            self._link_biometric_users()
        return result

    def _link_biometric_users(self):
        """ Link the device users with the biometric ID of the employees, and process their waiting punches. """
        for employee in self:
            users = self.env['hr.biometric.device.user'].sudo().search([
                ('user_code', '=', employee.biometric_code), ('employee_id', '=', False),
                ('company_id', '=', employee.company_id.id),
            ])
            users.write({'employee_id': employee.id})
            self.env['hr.biometric.log'].sudo().search([
                ('user_code', '=', employee.biometric_code), ('state', '=', 'unmapped'),
                ('company_id', '=', employee.company_id.id),
            ])._process()

    def _biometric_planned_shifts(self, start, end):
        """ :return: [(day, start, stop)] of the working schedule from `start` to `end`, time off left in: one shift per
            day, from its first interval to its last one; a night belongs to the day it starts, the calendar cuts it
            at midnight. """
        self.ensure_one()
        calendar = self.resource_calendar_id
        if not calendar:
            return []
        tz = pytz.timezone(self.tz or 'UTC')
        intervals = calendar._attendance_intervals_batch(
            start, end, resources=self.resource_id, tz=tz)[self.resource_id.id]
        shifts = []
        for interval_start, stop, _meta in sorted(intervals, key=lambda interval: interval[0]):
            local = interval_start.astimezone(tz)
            if shifts:
                day, shift_start, shift_stop = shifts[-1]
                night = (local.time() == time.min and local.date() == day + timedelta(days=1)
                         and local - shift_stop <= timedelta(seconds=1) and shift_start.time() != time.min)
                if night or local.date() == day:
                    shifts[-1] = (day, shift_start, stop)
                    continue
            shifts.append((local.date(), local, stop))
        return shifts

    def _biometric_shifts(self, start, end):
        """ :return: [(start, stop)] of the shifts, in UTC (naive) """
        return [tuple(moment.astimezone(pytz.utc).replace(tzinfo=None) for moment in shift[1:])
                for shift in self.sudo()._biometric_planned_shifts(start, end)]

    def _assign_biometric_code(self):
        """ Give the next free number as biometric ID to the employees without one. """
        todo = self.filtered(lambda e: not e.biometric_code)
        for company in todo.company_id:
            employees = todo.filtered(lambda e: e.company_id == company)
            codes = self.sudo().search([('company_id', '=', company.id),
                                        ('biometric_code', '!=', False)]).mapped('biometric_code')
            number = max([int(code) for code in codes if code.isdigit()], default=0)
            for employee in employees:
                number += 1
                employee.sudo().biometric_code = str(number)

    def action_biometric_send(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Send to Biometric Devices'),
            'res_model': 'hr.biometric.export',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_employee_ids': self.ids},
        }

    def action_biometric_remove(self):
        self.ensure_one()
        users = self.biometric_user_ids.filtered(lambda u: u.state != 'to_delete')
        users.action_remove_from_device()
