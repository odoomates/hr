from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    payslip_folder_id = fields.Many2one('om.documents.folder', string='Payslips Folder', copy=False,
                                        ondelete='set null', groups='om_hr_payroll.group_hr_payroll_user')

    def _get_payslip_documents_folder(self, parent):
        """ :return: the folder of the payslips of the employee in `parent`, created the first time, in the company
                     of the employee and reached like `parent` """
        self.ensure_one()
        employee = self.sudo()
        folder = employee.payslip_folder_id
        if folder and folder.parent_id == parent:
            return folder
        folder = self.env['om.documents.folder'].sudo().create({
            'name': employee.name,
            'parent_id': parent.id,
            'company_id': employee.company_id.id,
            'owner_id': parent.owner_id.id,
        })
        employee.payslip_folder_id = folder
        return folder
