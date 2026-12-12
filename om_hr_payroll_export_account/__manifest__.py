{
    'name': 'Payroll Bank Files: Payments',
    'version': '20.0.1.0.5',
    'category': 'Human Resources/Payroll',
    'summary': 'Register the salary payments in Accounting when exporting the bank file of the payslips',
    'author': 'Odoo Mates',
    'maintainer': 'Odoo Mates',
    'support': 'odoomates@gmail.com',
    'license': 'LGPL-3',
    'depends': ['om_hr_payroll_export', 'om_hr_payroll_account'],
    'data': [
        'views/om_hr_payroll_export_views.xml',
    ],
    'images': ['static/description/banner.gif'],
    'auto_install': True,
}
