from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    sign_employee_document_sync = fields.Boolean(
        string='Signed Documents in the Employee Folder', default=True,
        help='Once everyone signed a document concerning an employee, e.g. a policy or a contract, its signed PDF '
             'is kept in the folder of the employee in Documents.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    sign_employee_document_sync = fields.Boolean(related='company_id.sign_employee_document_sync', readonly=False)
