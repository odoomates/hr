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
        """ :return: the domain of the attendances themselves, without those Odoo adds on the days of absence """
        return [('in_mode', '!=', 'technical')]

    def _biometric_untouched(self, logs):
        """ :return: whether the attendances are still what the punches `logs` made: nobody corrected, approved or
            refused them since. """
        for attendance in self:
            decided = attendance.overtime_status == 'refused' or (
                attendance.overtime_status == 'approved'
                and attendance.employee_id.company_id.attendance_overtime_validation == 'by_manager')
            if not attendance.in_device_id or attendance.write_uid != attendance.create_uid or decided:
                return False
            punches = logs.filtered(lambda log: log.attendance_id == attendance)
            if attendance.check_in not in punches.filtered(lambda log: log.punch == 'in').mapped('timestamp'):
                return False
            outs = punches.filtered(lambda log: log.punch == 'out').mapped('timestamp')
            forgotten = attendance.biometric_review and attendance.check_in
            if attendance.check_out != (max(outs) if outs else forgotten):
                return False
        return True

    def action_biometric_reviewed(self):
        self.biometric_review = False
