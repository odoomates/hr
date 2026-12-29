from datetime import UTC, date, datetime, time, timedelta

from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestShiftHolidays(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, 'om_shift_holidays', groups='hr_holidays.group_hr_holidays_employee')
        cls.officer = new_test_user(cls.env, 'om_shift_holidays_officer',
                                    groups='base.group_user,hr_holidays.group_hr_holidays_manager')
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Rostered Employee', 'user_id': cls.user.id, 'tz': 'UTC',
            'date_version': date(2026, 1, 1), 'contract_date_start': date(2026, 1, 1)})
        # the demo data has a mandatory day in a week, i.e. on the day of the test when it runs on a Monday
        cls.env['hr.leave.mandatory.day'].search([]).unlink()
        # a day to come: the planning only changes the slots not over yet
        today = date.today()
        cls.day = today + timedelta(days=7 - today.weekday())
        cls.shift = cls.env['om.planning.slot'].create(
            cls.env.ref('om_hr_shift.template_morning').with_context(tz='UTC')._shift_values(cls.day, cls.employee))
        cls.shift.action_publish()
        cls.time_type = cls.env['hr.work.entry.type'].create({
            'name': 'Shift Holidays Leave', 'code': 'SHIFTHOL', 'count_as': 'absence', 'requires_allocation': False,
            'request_unit': 'day', 'unit_of_measure': 'day', 'leave_validation_type': 'hr'})

    def hours(self):
        """ :return: the working hours of the employee on the day, as (from, to) """
        start, stop = datetime.combine(self.day, time.min, UTC), datetime.combine(self.day, time.max, UTC)
        return [(begin.hour + begin.minute / 60, end.hour + end.minute / 60)
                for begin, end, _meta in self.employee._get_expected_attendances(start, stop)]

    def scheduled(self):
        """ :return: the hours of the schedule of the employee on the day, time off left in, as (from, to) """
        start, stop = datetime.combine(self.day, time.min, UTC), datetime.combine(self.day, time.max, UTC)
        resource = self.employee.resource_id
        intervals = self.employee.roster_calendar_id._attendance_intervals_batch(
            start, stop, resources_per_tz=resource._get_resources_per_tz())[resource.id]
        return [(begin.hour + begin.minute / 60, end.hour + end.minute / 60) for begin, end, _meta in intervals]

    def time_off(self, policy):
        self.employee.company_id.planning_time_off_policy = policy
        leave = self.env['hr.leave'].with_user(self.user).create({
            'employee_id': self.employee.id, 'work_entry_type_id': self.time_type.id,
            'request_date_from': self.day, 'request_date_to': self.day})
        self.assertEqual(leave.state, 'confirm')
        return leave.with_user(self.officer)

    def approve(self, leave):
        while leave.state in ('confirm', 'validate1'):
            leave.action_approve()
        self.assertEqual(leave.state, 'validate')

    def test_pending_time_off_is_a_conflict(self):
        self.assertTrue(self.employee.roster_calendar_id)
        self.time_off('warn')
        types = [problem['type'] for problem in self.shift._planning_check()[self.shift.id]]
        self.assertIn('time_off_pending', types, 'a rostered shift still shows the time off to approve')

    def test_warn_keeps_the_shift(self):
        shift_hours = self.hours()
        leave = self.time_off('warn')
        self.approve(leave)
        self.assertEqual(self.shift.resource_ids, self.employee.resource_id)
        self.assertFalse(leave.shift_attendance_ids)
        self.assertEqual(self.hours(), [], 'on time off all the shift')
        self.assertTrue(shift_hours)
        self.assertIn('leave', [problem['type'] for problem in self.shift._planning_check()[self.shift.id]])

    def test_unassign_keeps_the_hours_of_the_time_off(self):
        shift_lines = [(line.date, line.hour_from, line.hour_to) for line in self.shift.roster_attendance_ids]
        shift_hours = self.scheduled()
        leave = self.time_off('unassign')
        self.approve(leave)
        self.assertTrue(self.shift.is_open, 'the shift is open to the others')
        self.assertFalse(self.shift.roster_attendance_ids)
        self.assertEqual([(line.date, line.hour_from, line.hour_to) for line in leave.shift_attendance_ids],
                         shift_lines, 'the hours of the shift stay on the schedule, kept by the time off')
        self.assertEqual(leave.shift_attendance_ids.calendar_id, self.employee.roster_calendar_id)
        self.assertEqual(leave.number_of_days, 1)
        # still a working day on the schedule, all of it on time off
        self.assertEqual(self.scheduled(), shift_hours)
        self.assertEqual(self.hours(), [])

    def test_refused_time_off_removes_the_kept_hours(self):
        leave = self.time_off('unassign')
        self.approve(leave)
        kept = leave.shift_attendance_ids
        self.assertTrue(kept)
        leave.action_refuse()
        self.assertFalse(kept.exists(), 'the shift went to the others: the day is free again')
        self.assertEqual(self.scheduled(), [])

    def test_cancelled_time_off_removes_the_kept_hours(self):
        leave = self.time_off('unassign')
        self.approve(leave)
        kept = leave.shift_attendance_ids
        leave.sudo()._force_cancel()
        self.assertFalse(kept.exists())
