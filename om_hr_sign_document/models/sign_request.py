from odoo import fields, models


class SignRequest(models.Model):
    _inherit = 'sign.request'

    employee_document_id = fields.Many2one('om.documents.document', readonly=True, copy=False)

    def _complete(self):
        result = super()._complete()
        self._file_employee_document()
        return result

    def _file_employee_document(self):
        """ The signed PDF in the folder of the employee the request is about: the employee, or the record of an
        employee, e.g. their answer to a policy or the handover form of an asset. """
        for sign_request in self.sudo():
            record = sign_request._get_record()
            employee = self.env['hr.employee']._documents_employee_of(record) if record is not None else None
            if not employee or not sign_request.signed_attachment_id \
                    or not sign_request.company_id.sign_employee_document_sync:
                continue
            document = employee._documents_file(sign_request.signed_attachment_id, record=record)
            if document:
                sign_request.employee_document_id = document
