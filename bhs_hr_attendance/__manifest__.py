# -*- encoding: utf-8 -*-
{
    'name': "HR Attendance Management",
    'version': '20.0.1.0.4',
    'summary': 'HR Attendance Management',
    'category': 'HR',
    'description': """
        A product of Bac Ha Software allows to check in with location, multi workingtime, 
        tracking late minutes, restrict attendance with IP.
    """,
    "depends": ['web', 'html_editor', 'resource', 'hr', 'hr_attendance', 'hr_holidays','base_geolocalize'],
    # Same model (hr.attendance.location), fields, settings keys and systray as bhs_dynamic_attendance_tracker
    'excludes': ['bhs_dynamic_attendance_tracker'],
    'data': [
        'data/attendance_location_data.xml',
        'data/attendance_data.xml',
        'views/attendance_late_time_view.xml',
        'views/attendance_location_view.xml',
        'views/res_config_settings_views.xml',
        'views/res_users_view.xml',
        'views/resource_calendar_view.xml',
        'views/hr_work_location.xml',
        'views/search_name_attendances_view.xml',
        'views/hr_leave_view.xml',
        'security/ir.access.csv',
    ],
    'assets': {
        'web.assets_backend': [
            'bhs_hr_attendance/static/src/**/*',
        ],
        'web.assets_unit_tests': [
            'bhs_hr_attendance/static/tests/*.test.js',
        ],
        'web.assets_tests': [
            'bhs_hr_attendance/static/tests/tours/**/*',
        ],
    },
    'license': 'LGPL-3',
    'images': ['static/description/banner.gif'],

    'author': 'Bac Ha Software',
    'website': 'https://bachasoftware.com',
    'maintainer': 'Bac Ha Software',
    
    'installable': True,
    'application': True,
    'auto_install': False
}
