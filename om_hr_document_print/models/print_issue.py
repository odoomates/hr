from odoo import models


class PrintIssue(models.Model):
    _inherit = 'print.issue'

    def _on_issued(self):
        super()._on_issued()
        # a template with a document type filed it already, in the folder of the employee (see om_hr_document)
        if self.document_id or not self.attachment_id or not self.company_id.print_employee_document_sync:
            return
        record = self._get_record()
        employee = self.env['hr.employee']._documents_employee_of(record) if record else None
        if not employee:
            return
        self.document_id = employee.with_company(self.company_id)._documents_file(
            self.attachment_id, record=record, name='%s %s' % (self.template_id.name, self.name))
