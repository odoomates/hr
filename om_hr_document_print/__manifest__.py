{
    'name': 'HR Documents: Prints',
    'version': '20.0.1.0.5',
    'category': 'Human Resources/Payroll',
    'summary': 'The PDF of each print about an employee, e.g. a certificate or an asset handover form, kept in their '
               'folder of Documents',
    'author': 'Odoo Mates',
    'maintainer': 'Odoo Mates',
    'support': 'odoomates@gmail.com',
    'license': 'LGPL-3',
    'depends': ['om_hr_document', 'om_print_template_document'],
    'data': ['views/res_config_settings_views.xml'],
    'images': ['static/description/banner.gif'],
    'auto_install': True,
}
