from datetime import timedelta

from odoo import api, models


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    def _lateness_days(self):
        # the morning of a night shift counts for the day before, the evening before a shift at midnight for
        # the next day
        return {(attendance.employee_id, attendance.date - timedelta(days=before)) for attendance in self.sudo()
                if not attendance.source_attendance_id and attendance.date for before in (-1, 0, 1)}

    def _lateness_check_out(self):
        """ :return: the check-out of the employee: the time rules cut the overtime from the attendance """
        self.ensure_one()
        overtime = self.overtime_attendance_ids.filtered(
            lambda output: not output.source_stale and output.time_rule_id.threshold_operator != 'less_than')
        return max((self | overtime).mapped('check_out'))

    @staticmethod
    def _refresh_lateness(days):
        for employee, day in days:
            if employee.exists():
                employee._compute_lateness(day, day)

    @api.model_create_multi
    def create(self, vals_list):
        attendances = super().create(vals_list)
        self._refresh_lateness(attendances._lateness_days())
        return attendances

    def write(self, vals):
        if not {'check_in', 'check_out', 'employee_id'} & set(vals):
            return super().write(vals)
        before = self._lateness_days()
        result = super().write(vals)
        self._refresh_lateness(before | self._lateness_days())
        return result

    def unlink(self):
        days = self._lateness_days()
        result = super().unlink()
        self._refresh_lateness(days)
        return result
