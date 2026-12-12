import re
from datetime import date

from odoo import Command
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPayrollWps(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        rules = cls.env['hr.salary.rule']
        for xmlid in ('hr_rule_basic', 'hr_rule_unpaid_leave', 'hr_rule_allowances', 'hr_rule_deductions',
                      'hr_rule_taxable', 'hr_rule_net'):
            rules |= cls.env.ref('om_hr_payroll.%s' % xmlid)
        cls.structure = cls.env['hr.payroll.structure'].create({
            'name': 'WPS Structure', 'code': 'WPSTEST', 'parent_id': False, 'company_id': False,
            'rule_ids': [Command.set(rules.ids)]})
        cls.housing = cls.env['hr.salary.component'].create({
            'name': 'WPS Housing', 'code': 'HOUSING', 'category_id': cls.env.ref('om_hr_payroll.ALW').id,
            'company_id': False})
        cls.advance = cls.env['hr.salary.component'].create({
            'name': 'WPS Advance', 'code': 'ADVANCE', 'category_id': cls.env.ref('om_hr_payroll.DED').id,
            'company_id': False})
        cls.qatar = cls.new_company('WPS Doha', 'qa', 'QAR', '10007230', 'QA33CBQA000000004030520252101', 'CBQ')
        cls.uae = cls.new_company('WPS Dubai', 'ae', 'AED', '965625', 'AE070331234567890123456', '302620122')
        cls.qatar_layout = cls.env.ref('om_hr_payroll_wps.layout_wps_qatar_sif')
        cls.uae_layout = cls.env.ref('om_hr_payroll_wps.layout_wps_uae_sif')

    @classmethod
    def new_company(cls, name, country, currency, employer_id, iban, code):
        currency = cls.env['res.currency'].with_context(active_test=False).search([('name', '=', currency)])
        currency.active = True
        company = cls.env['res.company'].create({
            'name': name, 'country_id': cls.env.ref('base.%s' % country).id, 'currency_id': currency.id})
        if 'journal_id' in cls.env['hr.payslip']._fields:
            cls.env['account.journal'].create({
                'name': 'Salaries %s' % name, 'code': 'S%s' % country.upper(), 'type': 'general',
                'company_id': company.id})
        account = cls.env['res.partner.bank'].with_company(company).create({
            'account_number': iban, 'partner_id': company.partner_id.id, 'clearing_number': code,
            'allow_out_payment': True})
        company.write({'wps_employer_id': employer_id, 'wps_bank_account_id': account.id})
        cls.env.user.company_ids |= company
        return company

    def new_employee(self, company, name, wage, iban, code, components=None, **values):
        employee = self.env['hr.employee'].with_company(company).create(dict({
            'name': name, 'company_id': company.id, 'date_version': date(2026, 1, 1),
            'contract_date_start': date(2026, 1, 1), 'wage': wage, 'struct_id': self.structure.id}, **values))
        employee.bank_account_ids = self.env['res.partner.bank'].with_company(company).create({
            'account_number': iban, 'partner_id': employee.work_contact_id.id, 'clearing_number': code,
            'allow_out_payment': True})
        if components:
            employee.version_id.salary_component_ids = [
                Command.create({'component_id': component.id, 'amount': amount})
                for component, amount in components.items()]
        return employee

    def confirmed_payslip(self, employee, month=6):
        with Form(self.env['hr.payslip'].with_company(employee.company_id)) as form:
            form.employee_id = employee
            form.date_from = date(2026, month, 1)
            form.date_to = date(2026, month, 30)
        payslip = form.record
        payslip.compute_sheet()
        payslip.write({'state': 'done', 'number': 'SLIP/%s' % payslip.id})
        return payslip

    def wizard(self, payslips, layout):
        company = payslips.company_id[:1]
        action = payslips.with_company(company).action_export_bank_file()
        with Form(self.env[action['res_model']].with_company(company).with_context(**action['context'])) as form:
            form.layout_id = layout
        return form.record

    def export(self, payslips, layout):
        wizard = self.wizard(payslips, layout)
        self.assertFalse(wizard.has_problems, wizard.problems)
        action = wizard.action_download()
        attachment_id = int(re.search(r'/web/content/(\d+)', action['url']).group(1))
        export = self.env['file.export'].search([('attachment_id', '=', attachment_id)])
        return export, export.attachment_id.raw.content.decode().split('\r\n')

    def test_qatar_sif(self):
        with_qid = self.new_employee(self.qatar, 'Mustapha Abdullah', 15000.0, 'QA26DOHB000000000000693123456', 'DBQ',
                                     components={self.housing: 2500.0, self.advance: 1500.0},
                                     identification_id='27822001001')
        with_visa = self.new_employee(self.qatar, 'Aleksandr Popov', 13000.0, 'QA86CBQA000000000000693123457', 'CBQ',
                                      visa_no='222225522612')
        payslips = self.confirmed_payslip(with_qid) | self.confirmed_payslip(with_visa)
        export, rows = self.export(payslips, self.qatar_layout)
        self.assertEqual(rows[0], 'Employer EID,File Creation Date,File Creation Time,Payer EID,Payer QID,'
                                  'Payer Bank Short Name,Payer IBAN,Salary Year and Month,Total Salaries,'
                                  'Total Records,SIF Version')
        header = rows[1].split(',')
        self.assertEqual(header[3:], ['10007230', '', 'CBQ', 'QA33CBQA000000004030520252101', '202606', '29000.00',
                                      '2', '1'])
        self.assertEqual(header[0], '10007230')
        # the date and the time of the file are the ones of its name
        self.assertEqual(export.name, 'SIF_10007230_CBQ_%s_%s.csv' % (header[1], header[2]))
        self.assertEqual(len(rows[2].split(',')), 22)
        self.assertTrue(rows[2].startswith('Record Sequence,Employee QID,Employee Visa ID,Employee Name,'))
        self.assertEqual(rows[3], '000001,,222225522612,Aleksandr Popov,CBQ,QA86CBQA000000000000693123457,M,22,'
                                  '13000.00,13000.00,0.00,0.00,0.00,,,0.00,0.00,0.00,0.00,,,')
        self.assertEqual(rows[4], '000002,27822001001,,Mustapha Abdullah,DBQ,QA26DOHB000000000000693123456,M,22,'
                                  '16000.00,15000.00,0.00,2500.00,1500.00,,Deductions,2500.00,0.00,0.00,0.00,99,,')
        self.assertEqual(rows[5:], [''])
        self.assertTrue(all(payslips.mapped('exported')))

    def test_uae_sif(self):
        fixed_only = self.new_employee(self.uae, 'Rahul Menon', 4000.0, 'AE160240043520123456701', '802420101',
                                       wps_person_id='915012345663')
        with_variable = self.new_employee(self.uae, 'Fatima Al Zaabi', 9000.0, 'AE020340000221234567001',
                                          '703420114', components={self.housing: 3000.0},
                                          wps_person_id='10015012345664')
        self.uae_layout.wps_variable_codes = 'HOUSING'
        self.structure.rule_ids |= self.env['hr.salary.rule'].create({
            'name': 'WPS Housing', 'code': 'HOUSING', 'sequence': 50,
            'category_id': self.env.ref('om_hr_payroll.ALW').id, 'condition_select': 'none', 'amount_select': 'code',
            'amount_python_compute': 'result = components.HOUSING', 'company_id': False})
        self.structure.rule_ids -= self.env.ref('om_hr_payroll.hr_rule_allowances')
        payslips = self.confirmed_payslip(fixed_only) | self.confirmed_payslip(with_variable)
        export, rows = self.export(payslips, self.uae_layout)
        self.assertEqual(rows[:3], [
            'EDR,10015012345664,703420114,AE020340000221234567001,2026-06-01,2026-06-30,30,9000.00,3000.00,0',
            'EVP,10015012345664,703420114,3000.00,0.00,0.00,0.00,0.00,0.00,0.00',
            'EDR,00915012345663,802420101,AE160240043520123456701,2026-06-01,2026-06-30,30,4000.00,0.00,0',
        ])
        scr = rows[3].split(',')
        self.assertEqual(scr[:3], ['SCR', '0000000965625', '302620122'])
        self.assertEqual(scr[5:9], ['062026', '2', '16000.00', 'AED'])
        self.assertEqual(rows[4:], [''])
        # employer ID, then the date and time of the SCR record: YYMMDDHHMMSS
        stamp = scr[3][2:].replace('-', '') + scr[4]
        self.assertRegex(export.name, r'^0000000965625%s\d\d\.SIF$' % stamp)

    def test_unpaid_days(self):
        employee = self.new_employee(self.uae, 'Unpaid Leave', 3000.0, 'AE160240043520123456702', '802420101',
                                     wps_person_id='10015012345665')
        payslip = self.confirmed_payslip(employee)
        payslip.worked_days_line_ids = [Command.clear(), Command.create({
            'name': 'Working days', 'code': 'WORK100', 'number_of_days': 22.0, 'number_of_hours': 176.0,
            'version_id': payslip.version_id.id}), Command.create({
                'name': 'Unpaid', 'code': 'UNPAID', 'number_of_days': -2.0, 'number_of_hours': -16.0,
                'paid_rate': 0.0, 'version_id': payslip.version_id.id}), Command.create({
                    'name': 'Paid', 'code': 'LEAVE', 'number_of_days': -3.0, 'number_of_hours': -24.0,
                    'paid_rate': 1.0, 'version_id': payslip.version_id.id})]
        self.assertEqual(payslip._wps_days(), {'calendar_days': 30, 'worked_days': 17, 'leave_days': 5.0,
                                               'unpaid_days': 2})

    def test_problems(self):
        no_ids = self.new_employee(self.uae, 'Mononym', 3000.0, 'QA26DOHB000000000000693123456', '12345',
                                   components={self.advance: 5000.0})
        no_qid = self.new_employee(self.qatar, 'Mononym', 3000.0, 'DOHB-693123456', '', identification_id='123')
        self.qatar.wps_employer_id = False
        problems = self.wizard(self.confirmed_payslip(no_qid), self.qatar_layout).problems
        self.assertIn('WPS Doha has no WPS Employer ID', problems)
        self.assertIn('the QID 123 is not 11 digits', problems)
        self.assertIn('Mononym: the name needs at least two parts', problems)
        self.assertIn('the account DOHB-693123456 has no clearing number', problems)
        self.assertIn('an account in another bank than the payer is given by its IBAN', problems)

        problems = self.wizard(self.confirmed_payslip(no_ids), self.uae_layout).problems
        self.assertIn('Mononym has no WPS Person ID', problems)
        self.assertIn('is not a UAE IBAN of 23 characters', problems)
        self.assertIn('the routing code 12345 is not 9 digits', problems)
        self.assertIn('the net salary is negative', problems)

        self.uae.wps_bank_account_id.clearing_number = False
        employee = self.new_employee(self.uae, 'Two Months', 3000.0, 'AE160240043520123456703', '802420101',
                                     wps_person_id='10015012345666')
        payslips = self.confirmed_payslip(employee) | self.confirmed_payslip(employee, month=9)
        problems = self.wizard(payslips, self.uae_layout).problems
        self.assertIn('the payslips are of 2 months', problems)
        self.assertRegex(problems, r'The payer account AE07 ?0331.* has no clearing number')

    def test_bank_transfer_layout_unchanged(self):
        """ The layouts without a WPS format keep the lines of the base module, one per transfer. """
        employee = self.new_employee(self.qatar, 'Plain Transfer', 3000.0, 'QA26DOHB000000000000693123499', 'DBQ')
        payslip = self.confirmed_payslip(employee)
        layout = self.env.ref('om_hr_payroll_export.layout_bank_transfer_csv')
        lines = layout._get_lines(payslip)
        self.assertEqual(len(lines), 1)
        self.assertNotIn('wps', lines[0])
        self.assertNotIn('Employer EID', layout._render(payslip)['content'].decode())
