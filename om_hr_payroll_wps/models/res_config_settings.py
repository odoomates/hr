from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    wps_employer_id = fields.Char(related='company_id.wps_employer_id', readonly=False)
    wps_company_partner_id = fields.Many2one(related='company_id.partner_id')
    wps_bank_account_id = fields.Many2one(related='company_id.wps_bank_account_id', readonly=False,
                                          domain="[('partner_id', '=', wps_company_partner_id)]")
    wps_payer_qid = fields.Char(related='company_id.wps_payer_qid', readonly=False)
