from odoo import api, fields, models


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    in_mode = fields.Selection(selection_add=[('biometric', 'Biometric Device')],
                               ondelete={'biometric': 'set default'})
    out_mode = fields.Selection(selection_add=[('biometric', 'Biometric Device')],
                                ondelete={'biometric': 'set default'})
    in_device_id = fields.Many2one('hr.biometric.device', string='Check-In Device', readonly=True,
                                   index='btree_not_null')
    out_device_id = fields.Many2one('hr.biometric.device', string='Check-Out Device', readonly=True)
    biometric_review = fields.Boolean(string='To Review', copy=False,
                                      help='No check-out was punched: the attendance was closed at its check-in.')

    @api.model
    def _biometric_domain(self):
        """ :return: the domain of the attendances themselves. The time rules cut an attendance and put the overtime
            in outputs, or mark it as overtime itself; the outputs left without their attendance are stale. """
        return [('source_attendance_id', '=', False), ('in_mode', '!=', 'technical'),
                '|', ('time_rule_id', '=', False), ('source_stale', '=', False)]

    def _biometric_parts(self):
        """ :return: the attendance and what the time rules cut from it, without the missing hours they add nor what
            a correction made stale """
        return self | self.sudo().overtime_attendance_ids.filtered(
            lambda output: not output.source_stale and output.time_rule_id.threshold_operator != 'less_than')

    def _biometric_end(self):
        """ :return: the check-out of the employee, before the time rules cut the attendance """
        self.ensure_one()
        return self.check_out and max(self._biometric_parts().mapped('check_out'))

    def _biometric_reopen(self):
        """ Take back what the time rules made of the attendances, before their check-out changes. """
        for attendance in self.filtered(lambda a: a.time_rule_id or a.overtime_attendance_ids):
            attendance.overtime_attendance_ids.unlink()
            attendance.with_context(skip_time_rules=True).write({
                'time_rule_id': False,
                'work_entry_type_id': attendance.employee_id.company_id.attendance_work_entry_type_id.id})

    def _biometric_untouched(self, logs):
        """ :return: whether the attendances are still what the punches `logs` made: nobody corrected, approved or
            refused them since. """
        for attendance in self:
            parts = attendance | attendance.overtime_attendance_ids
            if attendance.in_mode != 'biometric' or any(
                    part.state == 'refused' or part.source_stale or part.write_uid != part.create_uid
                    for part in parts):
                return False
            punches = logs.filtered(lambda log: log.attendance_id == attendance)
            if attendance.check_in not in punches.filtered(lambda log: log.punch == 'in').mapped('timestamp'):
                return False
            outs = punches.filtered(lambda log: log.punch == 'out').mapped('timestamp')
            forgotten = attendance.biometric_review and attendance.check_in
            if attendance._biometric_end() != (max(outs) if outs else forgotten):
                return False
        return True

    def action_biometric_reviewed(self):
        self.biometric_review = False
