{
    'name': 'Payroll WPS Files',
    'version': '20.0.1.0.2',
    'category': 'Human Resources/Payroll',
    'summary': 'Wage Protection System salary files from the payslips: Qatar SIF and UAE SIF, checked before '
               'they go to the bank',
    'author': 'Odoo Mates',
    'maintainer': 'Odoo Mates',
    'support': 'odoomates@gmail.com',
    'license': 'LGPL-3',
    'depends': ['om_file_layout', 'om_hr_payroll', 'om_hr_payroll_export'],
    'data': [
        'data/clearing_label_data.xml',
        'data/om_file_layout_data.xml',
        'views/file_layout_views.xml',
        'views/hr_employee_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'images': ['static/description/banner.gif'],
}
