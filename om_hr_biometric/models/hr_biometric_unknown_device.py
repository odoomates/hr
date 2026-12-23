import re
from datetime import timedelta

from odoo import api, fields, models

SERIAL_NUMBER = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{3,39}')
# anybody can call the address of the devices: what is kept of the unknown ones is bounded
MAX_UNKNOWN = 50
KEEP_UNKNOWN = timedelta(days=30)
CONTACT_DELAY = timedelta(minutes=1)


class HrBiometricUnknownDevice(models.Model):
    """ A device that calls Odoo and is not set up: its punches are refused until a manager adds it. """
    _name = 'hr.biometric.unknown.device'
    _description = 'Unknown Biometric Device'
    _rec_name = 'serial_number'
    _order = 'last_contact desc, id desc'

    active = fields.Boolean(default=True)
    serial_number = fields.Char(required=True, readonly=True)
    ip_address = fields.Char(string='IP Address', readonly=True, help='The address the device last called from.')
    first_contact = fields.Datetime(readonly=True, default=fields.Datetime.now)
    last_contact = fields.Datetime(readonly=True, default=fields.Datetime.now)

    _sql_constraints = [
        ('serial_number_uniq', 'UNIQUE(serial_number)', 'This device is already listed.'),
    ]

    @api.model
    def _record(self, serial_number, address):
        """ Keep a trace of the call of a device nobody set up. """
        if not SERIAL_NUMBER.fullmatch(serial_number or ''):
            return
        if self.env['hr.biometric.device'].sudo().with_context(active_test=False).search_count(
                [('serial_number', '=', serial_number)], limit=1):
            # known, and refused: archived, not an ADMS device, or not at an allowed address
            return
        Unknown = self.sudo().with_context(active_test=False)
        now = fields.Datetime.now()
        unknown = Unknown.search([('serial_number', '=', serial_number)])
        if unknown:
            if now - unknown.last_contact >= CONTACT_DELAY:
                unknown.write({'last_contact': now, 'ip_address': address})
        elif Unknown.search_count([], limit=MAX_UNKNOWN) < MAX_UNKNOWN:
            # two calls at once: the first one is kept
            self.env.cr.execute(
                """ INSERT INTO hr_biometric_unknown_device
                           (serial_number, ip_address, first_contact, last_contact, active, create_date, write_date)
                    VALUES (%s, %s, %s, %s, TRUE, %s, %s) ON CONFLICT DO NOTHING """,
                (serial_number, address, now, now, now, now))

    @api.model
    def _forget(self, devices):
        """ `devices` are set up now. """
        self.sudo().with_context(active_test=False).search([
            ('serial_number', 'in', devices.filtered('serial_number').mapped('serial_number'))]).unlink()

    @api.autovacuum
    def _gc_unknown_devices(self):
        self.with_context(active_test=False).search([
            ('last_contact', '<', fields.Datetime.now() - KEEP_UNKNOWN)]).unlink()

    def action_add(self):
        """ The form of a new device, filled in: to check and save. """
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Add the Device'),
            'res_model': 'hr.biometric.device',
            'view_mode': 'form',
            'context': {'default_name': self.env._('Device %s', self.serial_number),
                        'default_serial_number': self.serial_number, 'default_protocol': 'adms'},
        }

    def action_ignore(self):
        self.active = False
