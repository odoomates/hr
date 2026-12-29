from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestPrintDocument(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.hr_user = new_test_user(cls.env, 'om_printdoc_officer', groups='base.group_user,hr.group_hr_user')
        cls.employee = cls.env['hr.employee'].create({'name': 'Paula Print'})
        cls.employee_template = cls._template('Employment Letter', 'hr.employee')
        # a record of the employee: the prints about it go to the folder of the employee too
        cls.version_template = cls._template('Contract Summary', 'hr.version')

    @classmethod
    def _template(cls, name, model):
        return cls.env['print.template'].create({
            'name': name, 'model_id': cls.env['ir.model']._get_id(model),
            'body_html': '<p>For <t t-out="object.display_name"/></p>'})

    def _issue(self, template, record):
        issue = self.env['print.issue'].with_user(self.hr_user)._create_from_template(template, record.ids)
        issue.action_issue()
        return issue

    def test_print_of_the_employee(self):
        issue = self._issue(self.employee_template, self.employee)
        document = issue.document_id
        self.assertTrue(document, 'filed without a document type on the template')
        self.assertEqual(document.folder_id, self.employee.documents_folder_id)
        self.assertEqual(document.employee_id, self.employee)
        self.assertFalse(document.type_id)
        issue.sudo().action_cancel('Replaced')
        self.assertFalse(document.active, 'a cancelled print leaves the folder')

    def test_print_of_a_record_of_the_employee(self):
        issue = self._issue(self.version_template, self.employee.version_id)
        document = issue.document_id
        self.assertEqual(document.folder_id, self.employee.documents_folder_id)
        self.assertEqual((document.res_model, document.res_id), ('hr.version', self.employee.version_id.id))
        self.assertEqual(document.employee_id, self.employee)

    def test_template_with_a_document_type(self):
        doc_type = self.env['om.documents.type'].create({
            'name': 'Employment Letter', 'model_id': self.env['ir.model']._get_id('hr.employee'),
            'has_expiry_date': False})
        self.employee_template.document_type_id = doc_type
        issue = self._issue(self.employee_template, self.employee)
        self.assertEqual(issue.document_id.type_id, doc_type, 'filed once, typed, by the template')
        self.assertEqual(issue.document_id.folder_id, self.employee.documents_folder_id)
        self.assertEqual(self.env['om.documents.document'].search_count([('res_model', '=', 'hr.employee'),
                                                                         ('res_id', '=', self.employee.id)]), 1)

    def test_typed_print_of_a_record_goes_to_the_employee(self):
        doc_type = self.env['om.documents.type'].create({
            'name': 'Contract Summary', 'model_id': self.env['ir.model']._get_id('hr.version'),
            'has_expiry_date': False})
        self.version_template.document_type_id = doc_type
        issue = self._issue(self.version_template, self.employee.version_id)
        self.assertEqual(issue.document_id.folder_id, self.employee.documents_folder_id,
                         'the folder of the employee, not the Expiring Documents folder')

    def test_not_about_an_employee(self):
        template = self._template('Partner Letter', 'res.partner')
        issue = self._issue(template, self.env['res.partner'].create({'name': 'Someone'}))
        self.assertFalse(issue.document_id)

    def test_turned_off(self):
        self.env.company.print_employee_document_sync = False
        self.assertFalse(self._issue(self.employee_template, self.employee).document_id)
