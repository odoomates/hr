from odoo import api, fields, models


class HrEmployee(models.Model):
    _name = 'hr.employee'
    _inherit = ['hr.employee', 'om.documents.expiry.mixin']

    documents_folder_id = fields.Many2one('om.documents.folder', copy=False,
                                          groups='hr.group_hr_user', ondelete='set null')

    def _get_documents_folder(self):
        """ The folder of the employee in the Employees folder of Documents, created the first time: the HR
        officers reach it, the other users do not. """
        self.ensure_one()
        root = self.env.ref('om_hr_document.folder_employees', raise_if_not_found=False)
        if not root:
            return super()._get_documents_folder()
        return self.sudo()._om_documents_record_folder(root.sudo(), 'documents_folder_id').with_env(self.env)

    def _get_documents_values(self):
        return dict(super()._get_documents_values(), partner_id=self.work_contact_id.id)

    def _document_responsible_users(self):
        """ The HR responsible of the contract, else the HR managers of the company. """
        self.ensure_one()
        responsible = self.sudo().version_id.hr_responsible_id
        if responsible:
            return responsible
        return self.env.ref('hr.group_hr_manager').sudo().all_user_ids.filtered(
            lambda user: self.company_id in user.company_ids and not user.share)

    def _document_holder_partner(self):
        self.ensure_one()
        return self.sudo().work_contact_id

    @api.model
    def _documents_employee_of(self, record):
        """ :return: the employee `record` belongs to: the employee itself, else the employee of its
                     ``employee_id`` field, e.g. a payslip, a certificate or an asset assignment; none for a
                     document of Documents, which keeps its own employee """
        Employee = self.env['hr.employee']
        if not record or len(record) != 1 or record._name == 'om.documents.document':
            return Employee
        if record._name == 'hr.employee':
            return record
        field = record._fields.get('employee_id')
        if field and field.type == 'many2one' and field.comodel_name == 'hr.employee':
            return record.sudo().employee_id
        return Employee

    def _documents_file(self, attachment, record=None, name=None, folder=None):
        """ :return: a document of the employee with a copy of `attachment`, in `folder` (the folder of the
                     employee by default), linked to `record` (the employee by default); none when no folder, or
                     when that record already has a document of the same file """
        self.ensure_one()
        record = record or self
        folder = folder or self._get_documents_folder()
        Document = self.env['om.documents.document'].sudo()
        if not folder or not attachment:
            return Document
        if attachment.checksum and Document.with_context(active_test=False).search_count([
                ('res_model', '=', record._name), ('res_id', '=', record.id),
                ('attachment_id.checksum', '=', attachment.checksum)], limit=1):
            return Document
        copy = attachment.sudo().with_context(om_documents_no_sync=True).copy(
            {'res_model': 'om.documents.document', 'res_id': 0})
        return Document.create({
            'name': name or attachment.name,
            'folder_id': folder.id,
            'attachment_id': copy.id,
            'res_model': record._name,
            'res_id': record.id,
            'owner_id': folder.sudo().owner_id.id or self.env.ref('base.user_root').id,
            'partner_id': self.sudo().work_contact_id.id,
        })
