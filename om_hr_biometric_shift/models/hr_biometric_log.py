from datetime import timedelta

from odoo import models

# a punch belongs to a shift from this long before its start to this long after its end
MARGIN = timedelta(hours=4)


class HrBiometricLog(models.Model):
    _inherit = 'hr.biometric.log'

    def _shift(self):
        """ :return: the published shift of the employee the punch belongs to, the nearest one """
        self.ensure_one()
        shifts = self.env['om.planning.slot'].sudo().search([
            ('resource_ids', 'in', self.employee_id.resource_id.ids), ('state', '=', 'published'),
            ('start_datetime', '<=', self.timestamp + MARGIN), ('end_datetime', '>=', self.timestamp - MARGIN),
        ])
        return min(shifts, key=lambda shift: min(abs(self.timestamp - shift.start_datetime),
                                                 abs(self.timestamp - shift.end_datetime)),
                   default=shifts)

    def _shift_at(self, moment):
        """ The published shifts of the employee come before the working schedule. """
        shifts = self.env['om.planning.slot'].sudo().search([
            ('resource_ids', 'in', self.employee_id.resource_id.ids), ('state', '=', 'published'),
            ('start_datetime', '<=', moment + MARGIN), ('end_datetime', '>=', moment - MARGIN)])
        return self._nearest_shift(moment, [(shift.start_datetime, shift.end_datetime) for shift in shifts]) \
            or super()._shift_at(moment)

    def _near_start(self, shift):
        return abs(self.timestamp - shift.start_datetime) <= abs(self.timestamp - shift.end_datetime)

    def _is_forgotten(self, attendance):
        """ An attendance opened before the shift of this punch, punched near its start, was never checked out. """
        shift = self._shift()
        if shift and attendance.check_in < shift.start_datetime - MARGIN and self._near_start(shift):
            return True
        return super()._is_forgotten(attendance)

    def _toggle(self, last, open_ok):
        """ A punch near the end of a shift checks out, even when the check-in was missed. """
        shift = self._shift()
        if shift and not open_ok:
            return 'in' if self._near_start(shift) else 'out'
        return super()._toggle(last, open_ok)
