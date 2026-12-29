{
    'name': 'Overtime in Payroll',
    'version': '20.0.1.0.10',
    'category': 'Human Resources/Payroll',
    'summary': 'Pay the validated overtime of the Attendances app on the payslips, at the rate of each time rule',
    'author': 'Odoo Mates',
    'maintainer': 'Odoo Mates',
    'support': 'odoomates@gmail.com',
    'license': 'LGPL-3',
    'depends': ['om_hr_payroll', 'hr_attendance'],
    'data': [
        'data/hr_salary_rule_data.xml',
        'views/hr_payslip_views.xml',
        'views/hr_attendance_views.xml',
    ],
    'images': ['static/description/banner.gif'],
    'auto_install': True,
}
