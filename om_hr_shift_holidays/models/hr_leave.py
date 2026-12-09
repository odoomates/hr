from odoo import api, fields, models
from odoo.fields import Command


class HrLeave(models.Model):
    """ The published shifts are the working schedule of a rostered employee. When an approved time off takes the
    employee off their shifts (the Unassign policy of the planning), the hours of those shifts stay on their
    schedule, kept by the time off: the time off still counts its working hours, and the shifts are open to the
    others. A refused or cancelled time off removes them again. """
    _inherit = 'hr.leave'

    shift_attendance_ids = fields.Many2many(
        'resource.calendar.attendance', 'hr_leave_shift_attendance_rel', 'leave_id', 'attendance_id',
        string='Kept Shift Hours', copy=False, readonly=True,
        help='The schedule lines of the shifts the employee was taken off by this time off.')

    def _planning_apply_time_off_policy(self):
        kept = {}
        for leave in self.sudo().filtered('employee_id'):
            employee = leave.employee_id
            if not employee.roster_calendar_id or employee.company_id.planning_time_off_policy != 'unassign':
                continue
            lines = leave._planning_overlapping_slots().roster_attendance_ids.filtered(
                lambda line, calendar=employee.roster_calendar_id: line.calendar_id == calendar)
            if lines:
                kept[leave] = lines.copy_data()
        result = super()._planning_apply_time_off_policy()
        Attendance = self.env['resource.calendar.attendance'].sudo()
        for leave, values in kept.items():
            leave.shift_attendance_ids = [Command.link(line.id) for line in Attendance.create(values)]
        return result

    def _remove_resource_leave(self):
        self.sudo().shift_attendance_ids.unlink()
        return super()._remove_resource_leave()

    @api.ondelete(at_uninstall=False)
    def _unlink_shift_attendance(self):
        self.sudo().shift_attendance_ids.unlink()
