# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class HrPayslipEmployees(models.TransientModel):
    _name = 'hr.payslip.employees'
    _description = 'Generate payslips for all selected employees'

    department_id = fields.Many2one(
        'hr.department', string='Department',
        help='Selects the employees of the department and of its sub-departments under contract during the period '
             'of the batch. Add or remove employees after.')
    employee_ids = fields.Many2many('hr.employee', 'hr_employee_group_rel', 'payslip_id', 'employee_id', 'Employees')

    @api.onchange('department_id')
    def _onchange_department_id(self):
        if not self.department_id:
            return
        run = self.env['hr.payslip.run'].browse(self.env.context.get('active_id')).exists()
        company = run.company_id or self.env.company
        employees = self.env['hr.employee'].search([
            ('department_id', 'child_of', self.department_id.id), ('company_id', '=', company.id)])
        if run:
            payslip = self.env['hr.payslip']
            employees = employees.filtered(
                lambda employee: payslip.get_versions(employee, run.date_start, run.date_end))
        self.employee_ids = employees

    def compute_sheet(self):
        active_id = self.env.context.get('active_id')
        if not active_id:
            raise UserError(_("Generate the payslips from a payslip batch."))
        run = self.env['hr.payslip.run'].browse(active_id)
        if not self.employee_ids:
            raise UserError(_("You must select employee(s) to generate payslip(s)."))
        other_company = self.employee_ids.filtered(lambda employee: employee.company_id != run.company_id)
        if other_company:
            raise UserError(_('The employees %(employees)s do not belong to the company of the batch %(company)s.',
                              employees=', '.join(other_company.mapped('name')), company=run.company_id.name))
        run._generate_payslips(self.employee_ids)
        return {'type': 'ir.actions.act_window_close'}
