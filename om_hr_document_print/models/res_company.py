from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    print_employee_document_sync = fields.Boolean(
        string='Prints in the Employee Folder', default=True,
        help='The PDF of each print about an employee, e.g. a certificate or an asset handover form, is kept in '
             'the folder of the employee in Documents, even when its template files no document type.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    print_employee_document_sync = fields.Boolean(related='company_id.print_employee_document_sync', readonly=False)
