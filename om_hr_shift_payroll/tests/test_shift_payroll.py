from datetime import date, datetime

from odoo import Command
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestShiftPayroll(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.night = cls.env.ref('om_hr_shift.template_night')
        cls.night.allowance = 20.0
        cls.rule = cls.env.ref('om_hr_shift_payroll.hr_rule_shift_allowance')
        basic = cls.env['hr.salary.rule'].create({
            'name': 'Basic', 'code': 'BASIC', 'sequence': 1, 'category_id': cls.env.ref('om_hr_payroll.BASIC').id,
            'amount_select': 'code', 'amount_python_compute': 'result = contract.wage'})
        net = cls.env.ref('om_hr_payroll.hr_rule_net')
        rules = basic | cls.rule
        if 'account_debit' in rules._fields:
            # payroll accounting is installed: a confirmed payslip is posted, so the rules need accounts
            cls.env['account.journal'].create({'name': 'Payroll Shifts', 'code': 'PAYSH', 'type': 'general'})
            rules.sudo().write({
                'account_debit': cls.env['account.account'].create({
                    'name': 'Payroll Expense Shift', 'code': 'PAYEXPSH', 'account_type': 'expense'}).id,
                'account_credit': cls.env['account.account'].create({
                    'name': 'Payroll Payable Shift', 'code': 'PAYPAYSH', 'account_type': 'liability_current'}).id,
            })
            net.sudo().write({'account_debit': False, 'account_credit': False})
        cls.structure = cls.env['hr.payroll.structure'].create({
            'name': 'Shift Structure', 'code': 'SHIFTS', 'rule_ids': [Command.set((rules | net).ids)]})
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Night Worker', 'tz': 'UTC', 'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1), 'wage': 3000.0, 'struct_id': cls.structure.id})
        cls.employee._start_rostering(date(2026, 9, 1))
        cls.shifts = cls.env['om.planning.slot'].create([
            cls.night._shift_values(date(2026, 9, day), cls.employee) for day in (7, 8, 9)])
        cls.shifts.action_publish()

    def payslip(self, month):
        with Form(self.env['hr.payslip']) as form:
            form.employee_id = self.employee
            form.date_from = date(2026, month, 1)
            form.date_to = date(2026, month, 28)
        payslip = form.record
        payslip.compute_sheet()
        return payslip

    @staticmethod
    def total(payslip):
        return sum(payslip.line_ids.filtered(lambda line: line.code == 'SHIFT_ALW').mapped('total'))

    def test_base_structure_pays_allowances(self):
        self.assertIn(self.rule, self.env.ref('om_hr_payroll.structure_base').rule_ids)

    def test_paid_once_time_off_left_out(self):
        self.env['resource.calendar.leaves'].create({
            'name': 'Sick', 'resource_id': self.employee.resource_id.id,
            'date_from': datetime(2026, 9, 8, 0, 0), 'date_to': datetime(2026, 9, 10, 0, 0)})
        september = self.payslip(9)
        self.assertEqual(self.total(september), 40, 'the night on time off is not paid')
        self.assertEqual(september.shift_ids, self.shifts[0] | self.shifts[2])
        september.action_payslip_done()
        self.assertEqual(self.total(self.payslip(10)), 0, 'paid once')

    def test_released_by_cancel(self):
        september = self.payslip(9)
        self.assertEqual(self.total(september), 60)
        september.action_payslip_done()
        september.action_payslip_cancel()
        self.assertFalse(self.shifts.payslip_id)
        self.assertEqual(self.total(self.payslip(10)), 60, 'due again on the next payslip')


@tagged('post_install', '-at_install')
class TestNightShiftPeriod(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        night = cls.env.ref('om_hr_shift.template_night')  # 22:00 to 06:00, a half-hour break at 02:00
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Month End Worker', 'tz': 'Asia/Kolkata', 'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1), 'wage': 3000.0,
            'struct_id': cls.env.ref('om_hr_payroll.structure_base').id})
        cls.employee._start_rostering(date(2026, 10, 1))
        cls.env['om.planning.slot'].create([
            night._shift_values(day, cls.employee)
            for day in (date(2026, 10, 31), date(2026, 11, 29), date(2026, 11, 30))]).action_publish()

    def worked(self, month, last_day, source):
        self.env.company.om_payroll_worked_days_source = source
        with Form(self.env['hr.payslip']) as form:
            form.employee_id = self.employee
            form.date_from = date(2026, month, 1)
            form.date_to = date(2026, month, last_day)
        line = form.record.worked_days_line_ids.filtered(lambda line: line.code == 'WORK100')
        return line.number_of_hours, line.number_of_days

    def test_shift_paid_in_the_month_it_starts(self):
        for source in ('work_entries', 'schedule'):
            with self.subTest(source=source):
                self.assertAlmostEqual(self.worked(10, 31, source)[0], 7.5, 2, 'the night of the 31st, all of it')
                self.assertAlmostEqual(self.worked(11, 30, source)[0], 15.0, 2, 'the nights of the 29th and the 30th')
                self.assertAlmostEqual(self.worked(12, 31, source)[0], 0.0, 2, 'no night starts in December')
        self.assertEqual(self.worked(11, 30, 'work_entries')[1], 15.0 / 8, 'days from the hours, as for any employee')
