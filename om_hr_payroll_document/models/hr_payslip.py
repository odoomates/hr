from odoo import fields, models

# the payslips filed by one run of the scheduled action: the next run takes the others
BATCH_SIZE = 50


class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    document_id = fields.Many2one('om.documents.document', readonly=True, copy=False,
                                  groups='om_hr_payroll.group_hr_payroll_user')
    document_to_file = fields.Boolean(readonly=True, copy=False, index='btree_not_null',
                                      groups='om_hr_payroll.group_hr_payroll_user')

    def action_payslip_done(self):
        result = super().action_payslip_done()
        to_file = self.filtered(lambda payslip: payslip.state == 'done' and payslip.company_id.payslip_document_sync
                                and payslip.company_id.payslip_document_folder_id)
        if to_file:
            to_file.sudo().document_to_file = True
            # the PDFs are rendered in the background: a batch of hundreds of payslips is confirmed at once
            self.env.ref('om_hr_payroll_document.ir_cron_file_payslip_documents')._trigger()
        return result

    def action_payslip_cancel(self):
        result = super().action_payslip_cancel()
        self._payslip_document_withdraw()
        return result

    def action_payslip_draft(self):
        result = super().action_payslip_draft()
        self._payslip_document_withdraw()
        return result

    def _payslip_document_withdraw(self):
        """ A payslip no longer confirmed: its document is archived, a new one is filed if it is confirmed again. """
        payslips = self.sudo()
        payslips.document_id.write({'active': False})
        payslips.write({'document_id': False, 'document_to_file': False})

    def _payslip_document_file(self):
        """ The PDF of each payslip as a document of the Payslips folder of its company, linked to the payslip. """
        for payslip in self.sudo():
            folder = payslip.company_id.payslip_document_folder_id
            if payslip.state != 'done' or not payslip.company_id.payslip_document_sync or not folder:
                payslip.document_to_file = False
                continue
            folder = payslip.employee_id._get_payslip_documents_folder(folder)
            pdf, name = payslip._om_render_pdf()
            attachment = self.env['ir.attachment'].with_context(om_documents_no_sync=True).create({
                'name': name,
                'raw': pdf,
                'mimetype': 'application/pdf',
                'res_model': 'om.documents.document',
                'res_id': 0,
            })
            document = self.env['om.documents.document'].create({
                'name': '%s - %s' % (payslip.number or payslip.name, payslip.employee_id.name),
                'folder_id': folder.id,
                'attachment_id': attachment.id,
                'res_model': payslip._name,
                'res_id': payslip.id,
                'owner_id': folder.owner_id.id or self.env.ref('base.user_root').id,
                'partner_id': payslip.employee_id.work_contact_id.id,
            })
            payslip.write({'document_id': document.id, 'document_to_file': False})

    def _cron_file_payslip_documents(self):
        payslips = self.sudo().search([('document_to_file', '=', True)], limit=BATCH_SIZE + 1)
        payslips[:BATCH_SIZE]._payslip_document_file()
        if len(payslips) > BATCH_SIZE:
            self.env.ref('om_hr_payroll_document.ir_cron_file_payslip_documents')._trigger()
