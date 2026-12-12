from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    wps_person_id = fields.Char(
        string='WPS Person ID', groups='hr.group_hr_user', tracking=True,
        help='UAE: the personal number of the employee at the Ministry of Human Resources, printed on the labour '
             'card (14 digits). Qatar files read the Identification No (QID) instead.')
