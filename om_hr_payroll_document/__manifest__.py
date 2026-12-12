{
    'name': 'Payslips in Documents',
    'version': '20.0.1.0.4',
    'category': 'Human Resources/Payroll',
    'summary': 'The PDF of each confirmed payslip kept in a Payslips folder of Documents, reached by payroll only',
    'author': 'Odoo Mates',
    'maintainer': 'Odoo Mates',
    'support': 'odoomates@gmail.com',
    'license': 'LGPL-3',
    'depends': ['om_hr_payroll', 'om_hr_document'],
    'data': [
        'data/om_hr_payroll_document_data.xml',
        'views/res_config_settings_views.xml',
    ],
    'images': ['static/description/banner.gif'],
    'auto_install': True,
}
