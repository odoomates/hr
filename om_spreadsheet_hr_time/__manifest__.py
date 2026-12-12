{
    'name': 'Time Off and Attendance Dashboard',
    'version': '20.0.1.0.6',
    'category': 'Human Resources/Payroll',
    'summary': 'Time off and attendance dashboard for Odoo 20 Community: time off, requests to approve, hours '
               'worked, overtime',
    'author': 'Odoo Mates',
    'maintainer': 'Odoo Mates',
    'support': 'odoomates@gmail.com',
    'license': 'LGPL-3',
    'depends': ['spreadsheet_dashboard', 'hr_holidays', 'hr_attendance'],
    'data': [
        'data/dashboards.xml',
    ],
    'assets': {
        'web.assets_tests': [
            'om_spreadsheet_hr_time/static/tests/tours/**/*',
        ],
    },
    'images': ['static/description/banner.gif'],
    'auto_install': True,
}
