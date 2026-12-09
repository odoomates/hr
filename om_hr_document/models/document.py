from odoo import api, fields, models

# the core fields of the employee holding the number of a document type, by type code
EMPLOYEE_NUMBER_FIELDS = {
    'NATIONAL_ID': 'identification_id',
    'PASSPORT': 'passport_id',
}


class DocumentsDocument(models.Model):
    _inherit = 'om.documents.document'

    employee_id = fields.Many2one(
        'hr.employee', compute='_compute_employee_id', store=True, index='btree_not_null',
        ondelete='cascade', check_company=True)
    department_id = fields.Many2one(related='employee_id.department_id', store=True, string='Department')

    @api.depends('res_model', 'res_id')
    def _compute_employee_id(self):
        """ The employee of the record of the document: the employee itself, or the employee of a payslip, a
        certificate, an asset assignment... """
        Employee = self.env['hr.employee']
        for document in self:
            if document.res_model == 'hr.employee':
                document.employee_id = document.res_id
                continue
            record = document._get_record()
            document.employee_id = Employee._documents_employee_of(record) if record is not None else False

    @api.model
    def _get_expiry_folder(self, doc_type, record=None):
        """ A document of a record belonging to an employee, e.g. the handover form of an asset assignment, goes
        to the folder of the employee when its type has no folder. """
        if not doc_type.folder_id and record is not None and not hasattr(record, '_get_documents_folder'):
            employee = self.env['hr.employee']._documents_employee_of(record)
            if employee:
                return employee.sudo()._get_documents_folder().with_env(self.env)
        return super()._get_expiry_folder(doc_type, record)

    @api.model_create_multi
    def create(self, vals_list):
        documents = super().create(vals_list)
        documents._hr_sync_employee_numbers()
        return documents

    def write(self, vals):
        result = super().write(vals)
        if {'number', 'type_id', 'active'} & set(vals):
            self._hr_sync_employee_numbers()
        return result

    def _hr_sync_employee_numbers(self):
        """ The number of a National ID or a passport is also set on the employee, where core HR shows it. """
        for document in self.filtered(lambda d: d.active and d.employee_id and d.type_id and d.number):
            field = EMPLOYEE_NUMBER_FIELDS.get(document.type_id.code)
            if field and document.employee_id.sudo()[field] != document.number:
                document.employee_id.sudo()[field] = document.number
