from odoo.fields import Command
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools.binary import BinaryBytes

from odoo.addons.om_sign.tests.common import SIGNATURE, blank_pdf


@tagged('post_install', '-at_install')
class TestSignDocument(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.hr_user = new_test_user(cls.env, 'om_signdoc_officer', groups='base.group_user,hr.group_hr_user',
                                    email='signdoc.officer@example.com')
        cls.user = new_test_user(cls.env, 'om_signdoc_employee', groups='base.group_user',
                                 email='signdoc.employee@example.com')
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Sara Signer', 'user_id': cls.user.id, 'work_email': 'sara@example.com'})

    def _signed_request(self, sign_request):
        sign_request.write({'document_file': BinaryBytes(blank_pdf()), 'document_filename': 'contract.pdf'})
        sign_request.action_send()
        for signer in sign_request.signer_ids:
            signer.sudo()._sign(signer.partner_id.name or 'Signer', SIGNATURE)
        self.assertEqual(sign_request.state, 'signed')
        return sign_request

    def test_signature_asked_from_the_employee_form(self):
        action = self.employee.with_user(self.hr_user).action_request_signature()
        sign_request = self._signed_request(self.env['sign.request'].browse(action['res_id']))
        document = sign_request.employee_document_id
        self.assertTrue(document)
        self.assertEqual(document.folder_id, self.employee.documents_folder_id)
        self.assertEqual(document.employee_id, self.employee)
        self.assertEqual(document.attachment_id.checksum, sign_request.signed_attachment_id.checksum)
        self.assertNotEqual(document.attachment_id, sign_request.signed_attachment_id,
                            'a copy: the request keeps its own')

    def test_signed_policy(self):
        policy = self.env['hr.policy'].with_user(self.hr_user).create({
            'name': 'IT Use', 'answer_type': 'sign', 'audience': 'employee',
            'employee_ids': [Command.set(self.employee.ids)]})
        version = self.env['hr.policy.version'].browse(policy.action_new_version()['res_id'])
        version.write({'content_type': 'pdf', 'document_file': BinaryBytes(blank_pdf()),
                       'document_filename': 'it.pdf'})
        version.with_user(self.hr_user).action_publish()
        assignment = version.assignment_ids
        assignment.sign_request_id.signer_ids.sudo()._sign('Sara Signer', SIGNATURE)
        document = assignment.sign_request_id.employee_document_id
        self.assertEqual(document.folder_id, self.employee.documents_folder_id)
        self.assertEqual((document.res_model, document.res_id), ('hr.policy.assignment', assignment.id))
        self.assertEqual(document.employee_id, self.employee)

    def test_not_about_an_employee(self):
        partner = self.env['res.partner'].create({'name': 'Customer', 'email': 'customer@example.com'})
        sign_request = self.env['sign.request'].create({
            'name': 'Agreement', 'signer_ids': [Command.create({'role_name': 'Customer', 'partner_id': partner.id})]})
        self._signed_request(sign_request)
        self.assertFalse(sign_request.employee_document_id)

    def test_turned_off(self):
        self.env.company.sign_employee_document_sync = False
        action = self.employee.with_user(self.hr_user).action_request_signature()
        sign_request = self._signed_request(self.env['sign.request'].browse(action['res_id']))
        self.assertFalse(sign_request.employee_document_id)
