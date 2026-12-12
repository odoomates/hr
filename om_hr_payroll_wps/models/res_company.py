from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    wps_employer_id = fields.Char(
        string='WPS Employer ID',
        help='The establishment ID of the company in the Wage Protection System: the establishment card number in '
             'Qatar, the employer ID of the Ministry of Human Resources in the UAE.')
    wps_bank_account_id = fields.Many2one(
        'res.partner.bank', string='WPS Payer Account', domain="[('partner_id', '=', partner_id)]",
        help='The account the salaries are paid from. Its clearing number is the bank code of the files: the short '
             'name of the bank in Qatar (e.g. QNB, CBQ), the routing code of the bank in the UAE. Leave empty to '
             'use the first account of the company.')
    wps_payer_qid = fields.Char(
        string='WPS Payer QID',
        help='Qatar: the QID of the person paying the salaries from a personal account. Leave empty when the '
             'company pays from its own account.')

    def _wps_bank_account(self):
        self.ensure_one()
        return self.wps_bank_account_id or self.partner_id.bank_ids[:1]
