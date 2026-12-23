from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import format_datetime

from .. import adms

VERIFY_TYPES = [('finger', 'Fingerprint'), ('face', 'Face'), ('card', 'Card'), ('password', 'Password'),
                ('palm', 'Palm'), ('other', 'Other')]
# verify modes the devices send with a punch
VERIFY_CODES = {'0': 'password', '1': 'finger', '2': 'card', '3': 'password', '4': 'card', '15': 'face',
                '25': 'palm'}

# punches received later than this are left to process again by hand
LATE_DELAY = timedelta(days=7)
# a punch belongs to a shift from this long before its start to this long after its end
SHIFT_MARGIN = timedelta(hours=4)


class HrBiometricLog(models.Model):
    """ A punch, as the device sent it. Never changed: processed into the attendances, again if needed. """
    _name = 'hr.biometric.log'
    _description = 'Biometric Punch'
    _order = 'timestamp desc, id desc'
    _rec_name = 'timestamp'

    device_id = fields.Many2one('hr.biometric.device', required=True, ondelete='restrict', index=True,
                                readonly=True)
    company_id = fields.Many2one(related='device_id.company_id', store=True, index=True)
    user_code = fields.Char(string='User ID', required=True, index=True, readonly=True)
    device_user_id = fields.Many2one('hr.biometric.device.user', ondelete='set null', readonly=True)
    employee_id = fields.Many2one('hr.employee', index=True, readonly=True)
    timestamp = fields.Datetime(string='Time', required=True, index=True, readonly=True)
    local_time = fields.Char(string='Device Time', readonly=True, help='The time on the clock of the device.')
    status = fields.Char(readonly=True, help='The status selected on the device (check in, check out...).')
    verify_code = fields.Char(readonly=True)
    verify_type = fields.Selection(VERIFY_TYPES, compute='_compute_verify_type', store=True)
    work_code = fields.Char(readonly=True)
    source = fields.Selection([('adms', 'ADMS'), ('import', 'Import')], required=True, default='import',
                              readonly=True)
    punch = fields.Selection([('in', 'Check In'), ('out', 'Check Out')], readonly=True)
    state = fields.Selection([
        ('new', 'To Process'),
        ('done', 'Done'),
        ('ignored', 'Ignored'),
        ('unmapped', 'Unknown User'),
        ('error', 'Error'),
    ], required=True, default='new', index=True, readonly=True)
    message = fields.Char(readonly=True)
    attendance_id = fields.Many2one('hr.attendance', ondelete='set null', index=True, readonly=True)

    _punch_uniq = models.Constraint('UNIQUE(device_id, user_code, timestamp)',
                                    'This punch was already received from this device.')

    @api.depends('verify_code')
    def _compute_verify_type(self):
        for log in self:
            log.verify_type = VERIFY_CODES.get(log.verify_code, 'other') if log.verify_code else False

    @api.model
    def _create_punches(self, device, punches, source):
        """ Store the punches of `device` not received yet: `punches` are dicts (user_code, local_time naive in
            the timezone of the device, status, verify_code, work_code). :return: the new punches, to process """
        rows = {}
        for punch in punches:
            timestamp = device._to_utc(punch['local_time'])
            rows.setdefault((punch['user_code'], timestamp), punch)
        if not rows:
            return self.browse()
        timestamps = [timestamp for _code, timestamp in rows]
        known = {(log.user_code, log.timestamp) for log in self.sudo().search([
            ('device_id', '=', device.id), ('timestamp', '>=', min(timestamps)),
            ('timestamp', '<=', max(timestamps)),
        ])}
        return self.sudo().create([{
            'device_id': device.id,
            'user_code': code,
            'timestamp': timestamp,
            'local_time': punch['local_time'].strftime(adms.DATETIME_FORMAT),
            'status': punch.get('status') or False,
            'verify_code': punch.get('verify_code') or False,
            'work_code': punch.get('work_code') or False,
            'source': source,
        } for (code, timestamp), punch in rows.items() if (code, timestamp) not in known])

    # Processing

    def _process(self):
        """ Turn the punches into check-ins and check-outs, employee by employee, in the order of time. A punch that
            fails keeps its error; the others go on. """
        logs = self.sudo().filtered(lambda log: log.state in ('new', 'unmapped'))
        logs._find_employees()
        logs = logs.filtered(lambda log: log.state == 'new')
        for employee_logs in logs.grouped('employee_id').values():
            if not employee_logs._process_late():
                employee_logs._process_in_order()
        return True

    def _process_late(self):
        """ Punches of one employee older than others already processed (a device that was offline): the attendances
            made since are made again, all the punches in the order of time. Left as they are when somebody changed
            them, when an attendance was entered by hand since, or when a punch would be lost.
            :return: whether the punches are processed """
        first = min(self.mapped('timestamp'))
        if fields.Datetime.now() - first > LATE_DELAY:
            return False
        employee = self.employee_id
        later = self.sudo().search([('employee_id', '=', employee.id), ('timestamp', '>', first),
                                    ('state', 'in', ('done', 'ignored', 'error')), ('id', 'not in', self.ids)])
        if not later:
            return False
        Attendance = self.env['hr.attendance'].sudo()
        domain = [('employee_id', '=', employee.id)] + Attendance._biometric_domain()
        attendances = Attendance.search(domain + [('check_in', '>', first)])
        around = Attendance.search(domain + [('check_in', '<=', first)], order='check_in desc', limit=1)
        # closed for want of a check-out: this punch may be it
        if around and (around in later.attendance_id or around.biometric_review
                       or (around.check_out and around._biometric_end() > first)):
            attendances |= around
        logs = later | self.sudo().search([('attendance_id', 'in', attendances.ids)])
        if logs.attendance_id - attendances or not attendances._biometric_untouched(logs):
            return False
        done = logs.filtered(lambda log: log.state == 'done')
        try:
            with self.env.cr.savepoint():
                logs._reset(attendances)
                (self | logs)._process_in_order()
                if any(log.state == 'error' for log in done):
                    raise UserError(self.env._('There are later attendances: process the period again.'))
        except (UserError, ValidationError):
            self.env.invalidate_all()
            return False
        return True

    def _reset(self, attendances):
        """ Forget what the punches became, and delete `attendances` with their overtime. """
        self.write({'state': 'new', 'punch': False, 'attendance_id': False, 'message': False})
        (attendances | attendances.overtime_attendance_ids).unlink()

    def _process_in_order(self):
        for log in self.sorted(lambda log: (log.timestamp, log.id)):
            try:
                with self.env.cr.savepoint():
                    log._process_one()
            except (UserError, ValidationError) as error:
                log.write({'state': 'error', 'message': str(error.args[0] if error.args else error)})

    def _find_employees(self):
        """ Set the device user and the employee of the punches; those of no employee are unmapped. """
        for (device, code), logs in self.grouped(lambda log: (log.device_id, log.user_code)).items():
            user = self.env['hr.biometric.device.user'].search([('device_id', '=', device.id),
                                                               ('user_code', '=', code)], limit=1)
            employee = user.employee_id or self.env['hr.employee'].search([
                ('biometric_code', '=', code), ('company_id', 'in', (device.company_id.id, False)),
            ], limit=1)
            if employee:
                logs.write({'device_user_id': user.id, 'employee_id': employee.id, 'state': 'new',
                            'message': False})
            else:
                logs.write({'device_user_id': user.id, 'employee_id': False, 'state': 'unmapped',
                            'message': self.env._('No employee has the user ID %s on this device.', code)})

    def _process_one(self):
        self.ensure_one()
        if self._is_repeated():
            return self._skip(self.env._('Repeated punch.'))
        punch = self.device_id._punch_direction(self.status)
        if punch == 'ignore':
            return self._skip(self.env._('The status %s is ignored.', self.status))
        last = self._last_attendance()
        open_ok = bool(last and not last.check_out and not self._is_forgotten(last))
        if punch == 'span':
            punch = 'out' if last and self._is_same_shift(last) else 'in'
            open_ok = punch == 'out' and not last.check_out
        if punch == 'toggle':
            punch = self._toggle(last, open_ok)
        if punch == 'in':
            return self._check_in(last, open_ok)
        return self._check_out(last, open_ok)

    def _is_forgotten(self, attendance):
        """ :return: whether the open `attendance` was never checked out, this punch starting a new one. Hook. """
        return self.timestamp - attendance.check_in > self._max_shift()

    def _toggle(self, last, open_ok):
        """ :return: 'in' or 'out', for a punch that alternates; `open_ok`: an attendance is open. Hook. """
        return 'out' if open_ok else 'in'

    def _is_same_shift(self, attendance):
        """ :return: whether the punch belongs to the shift `attendance` started. """
        if self.timestamp - attendance.check_in > self._max_shift():
            return False
        if self.device_id.attendance_mode != 'schedule':
            return True
        shift, started = self._shift_at(self.timestamp), self._shift_at(attendance.check_in)
        # a punch away from any shift goes on with the last one
        return not shift or not started or shift == started

    def _shift_at(self, moment):
        """ :return: (start, stop) of the shift of the working schedule nearest to `moment` (all in UTC), or None when
            none is near. Hook for other schedules. """
        return self._nearest_shift(moment, self.employee_id._biometric_shifts(
            pytz.utc.localize(moment - timedelta(days=2)), pytz.utc.localize(moment + timedelta(days=2))))

    @staticmethod
    def _nearest_shift(moment, shifts):
        """ :return: the (start, stop) of `shifts` nearest to `moment`, None beyond the margin """
        near = [(max(start - moment, moment - stop, timedelta(0)), start, stop) for start, stop in shifts
                if start - SHIFT_MARGIN <= moment <= stop + SHIFT_MARGIN]
        return min(near)[1:] if near else None

    def _max_shift(self):
        return timedelta(hours=self.device_id.company_id.biometric_max_shift or 16.0)

    def _is_repeated(self):
        window = timedelta(minutes=self.device_id.duplicate_window)
        return bool(self.search_count([
            ('employee_id', '=', self.employee_id.id), ('state', '=', 'done'), ('id', '!=', self.id),
            ('timestamp', '>=', self.timestamp - window), ('timestamp', '<=', self.timestamp),
        ], limit=1))

    def _attendance_domain(self):
        return [('employee_id', '=', self.employee_id.id)] + self.env['hr.attendance']._biometric_domain()

    def _last_attendance(self):
        return self.env['hr.attendance'].search(self._attendance_domain() + [('check_in', '<=', self.timestamp)],
                                                order='check_in desc', limit=1)

    def _next_attendance(self):
        return self.env['hr.attendance'].search(self._attendance_domain() + [('check_in', '>', self.timestamp)],
                                                order='check_in', limit=1)

    def _skip(self, message):
        self.write({'state': 'ignored', 'message': message})

    def _fail(self, message):
        self.write({'state': 'error', 'message': message})

    def _done(self, punch, attendance, message=False):
        self.write({'state': 'done', 'punch': punch, 'attendance_id': attendance.id, 'message': message})

    def _close_forgotten(self, attendance):
        """ `attendance` was never checked out: closed at its check-in, to be reviewed. """
        attendance.write({'check_out': attendance.check_in, 'biometric_review': True})
        attendance.message_post(body=self.env._(
            'No check-out was punched: closed at the check-in, to be corrected.'))

    def _check_in(self, last, open_ok):
        if open_ok:
            return self._skip(self.env._('Already checked in since %s.', format_datetime(self.env, last.check_in)))
        if last and (last.check_in == self.timestamp or (last.check_out and last._biometric_end() > self.timestamp)):
            return self._skip(self.env._('Within an existing attendance.'))
        if self._next_attendance():
            raise UserError(self.env._('There are later attendances: process the period again.'))
        if last and not last.check_out:
            self._close_forgotten(last)
        attendance = self.env['hr.attendance'].create({
            'employee_id': self.employee_id.id,
            'check_in': self.timestamp,
            'in_mode': 'biometric',
            'in_device_id': self.device_id.id,
        })
        return self._done('in', attendance)

    def _check_out(self, last, open_ok):
        if open_ok:
            last.write({'check_out': self.timestamp, 'out_mode': 'biometric', 'out_device_id': self.device_id.id})
            return self._done('out', last)
        if last and not last.check_out:
            self._close_forgotten(last)
            return self._fail(self.env._('Check-out without a check-in.'))
        if last and last._biometric_end() >= self.timestamp:
            return self._skip(self.env._('Within an existing attendance.'))
        if last and last.in_mode == 'biometric' and self.timestamp - last.check_in <= self._max_shift():
            # a later check-out of the same shift: the last one counts
            last._biometric_reopen()
            last.write({'check_out': self.timestamp, 'out_mode': 'biometric', 'out_device_id': self.device_id.id,
                        'biometric_review': False})
            return self._done('out', last, self.env._('Later check-out of the same attendance.'))
        return self._fail(self.env._('Check-out without a check-in.'))

    @api.model
    def _reprocess(self, date_from, date_to, devices=None, employees=None):
        """ Process again the punches from `date_from` to `date_to` (dates, in UTC): the attendances the devices
            created in the period are deleted and the punches replayed. """
        domain = [('timestamp', '>=', datetime.combine(date_from, time.min)),
                  ('timestamp', '<', datetime.combine(date_to + timedelta(days=1), time.min)),
                  ('state', '!=', 'unmapped')]
        if devices:
            domain.append(('device_id', 'in', devices.ids))
        if employees:
            domain.append(('employee_id', 'in', employees.ids))
        logs = self.sudo().search(domain)
        attendances = logs.attendance_id.filtered(lambda a: a.in_mode == 'biometric')
        logs |= self.sudo().search([('attendance_id', 'in', attendances.ids)])
        logs._reset(attendances)
        logs._process()
        return logs

    @api.model
    def _cron_process(self):
        self.sudo().search([('state', '=', 'new')], order='timestamp, id', limit=5000)._process()

    def action_process(self):
        self.filtered(lambda log: log.state in ('new', 'unmapped', 'error')).write({'state': 'new'})
        self._process()
