from datetime import date

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

from odoo.addons.om_hr_payroll_document.models import hr_payslip as payslip_module


@tagged('post_install', '-at_install')
class TestPayslipDocument(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.payroll_user = new_test_user(cls.env, 'om_paydoc_payroll',
                                         groups='base.group_user,om_hr_payroll.group_hr_payroll_user')
        cls.hr_officer = new_test_user(cls.env, 'om_paydoc_hr', groups='base.group_user,hr.group_hr_user')
        rules = cls.env.ref('om_hr_payroll.hr_rule_basic') | cls.env.ref('om_hr_payroll.hr_rule_net')
        structure = cls.env['hr.payroll.structure'].create({
            'name': 'Document Structure', 'code': 'DOCTEST', 'parent_id': False,
            'rule_ids': [Command.set(rules.ids)]})
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Paid Employee', 'date_version': date(2025, 1, 1), 'contract_date_start': date(2025, 1, 1),
            'wage': 3000.0, 'struct_id': structure.id})
        cls.folder = cls.env.ref('om_hr_payroll_document.folder_payslips')

    def _payslip(self):
        with Form(self.env['hr.payslip']) as form:
            form.employee_id = self.employee
            form.date_from = date(2026, 6, 1)
            form.date_to = date(2026, 6, 30)
        payslip = form.record
        payslip.compute_sheet()
        return payslip

    def _file(self):
        self.env['hr.payslip']._cron_file_payslip_documents()

    def test_confirmed_payslip_is_filed(self):
        self.assertEqual(self.env.company.payslip_document_folder_id, self.folder, 'the folder set on install')
        payslip = self._payslip()
        payslip.action_payslip_done()
        self.assertTrue(payslip.document_to_file, 'filed in the background')
        self._file()
        document = payslip.document_id
        self.assertTrue(document)
        self.assertFalse(payslip.document_to_file)
        self.assertEqual(document.folder_id.parent_id, self.folder, 'a folder per employee in the Payslips folder')
        self.assertEqual(document.folder_id, self.employee.payslip_folder_id)
        self.assertEqual(document.company_id, self.employee.company_id)
        self.assertEqual((document.res_model, document.res_id), ('hr.payslip', payslip.id))
        self.assertEqual(document.employee_id, self.employee)
        self.assertEqual(document.partner_id, self.employee.work_contact_id)
        self.assertTrue(document.attachment_id.raw)
        self.assertIn(self.employee.name, document.name)

    def test_only_payroll_reads_the_payslips(self):
        payslip = self._payslip()
        payslip.action_payslip_done()
        self._file()
        document = payslip.document_id
        document.with_user(self.payroll_user).read(['name'])
        with self.assertRaises(AccessError, msg='an HR officer outside payroll reads no wage'):
            document.with_user(self.hr_officer).read(['name'])

    def test_back_to_draft_and_cancel(self):
        payslip = self._payslip()
        payslip.action_payslip_done()
        self._file()
        first = payslip.document_id
        payslip.action_payslip_draft()
        self.assertFalse(first.active, 'archived with the payslip no longer confirmed')
        self.assertFalse(payslip.document_id)
        payslip.action_payslip_done()
        self._file()
        self.assertTrue(payslip.document_id)
        self.assertNotEqual(payslip.document_id, first, 'a new PDF, with the payslip as confirmed again')
        second = payslip.document_id
        payslip.action_payslip_cancel()
        self.assertFalse(second.active)

    def test_turned_off(self):
        self.env.company.payslip_document_sync = False
        payslip = self._payslip()
        payslip.action_payslip_done()
        self.assertFalse(payslip.document_to_file)
        self._file()
        self.assertFalse(payslip.document_id)

    def test_cron_takes_a_batch_at_a_time(self):
        payslips = self._payslip() | self._payslip()
        payslips.action_payslip_done()
        self.patch(type(self.env['hr.payslip']), '_payslip_document_file',
                   lambda records: records.sudo().write({'document_to_file': False}))
        self.patch(payslip_module, 'BATCH_SIZE', 1)
        self._file()
        self.assertEqual(len(payslips.filtered('document_to_file')), 1, 'one left for the next run')
