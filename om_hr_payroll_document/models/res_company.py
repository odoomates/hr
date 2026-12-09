from odoo import api, fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    payslip_document_sync = fields.Boolean(
        string='Payslips in Documents', default=True,
        help='The PDF of each confirmed payslip is kept in a folder of Documents.')
    payslip_document_folder_id = fields.Many2one(
        'om.documents.folder', string='Payslips Folder',
        default=lambda self: self.env.ref('om_hr_payroll_document.folder_payslips', raise_if_not_found=False))

    @api.model
    def _payslip_document_init_folder(self):
        folder = self.env.ref('om_hr_payroll_document.folder_payslips', raise_if_not_found=False)
        if folder:
            self.search([('payslip_document_folder_id', '=', False)]).payslip_document_folder_id = folder


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    payslip_document_sync = fields.Boolean(related='company_id.payslip_document_sync', readonly=False)
    payslip_document_folder_id = fields.Many2one(related='company_id.payslip_document_folder_id', readonly=False)
