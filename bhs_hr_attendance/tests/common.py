# -*- coding: utf-8 -*-
"""Shared fixtures of the bhs_hr_attendance tests.

Working schedule used everywhere (local time, Asia/Ho_Chi_Minh = UTC+7):
morning 08:30-12:00, afternoon 13:15-18:00, Monday to Friday.
"""
from datetime import date, datetime, timedelta

from odoo import Command
from odoo.tests import new_test_user

MODULE = 'bhs_hr_attendance'
TZ = 'Asia/Ho_Chi_Minh'
# A past Monday / Saturday (check-in in the future is rejected by the module)
MONDAY = date(2025, 9, 1)
SATURDAY = date(2025, 9, 6)


def utc(day, hour, minute=0):
    """Naive UTC datetime for a local (UTC+7) wall time on ``day``."""
    return datetime(day.year, day.month, day.day, hour, minute) - timedelta(hours=7)


class AttendanceCommon:

    @classmethod
    def _make_calendar(cls, name, hour_from=8.5, hour_to=18.0):
        return cls.env['resource.calendar'].create({
            'name': name,
            'hour_from': hour_from,
            'break_from': 12.0,
            'break_to': 13.25,
            'hour_to': hour_to,
            'attendance_ids': [Command.clear()] + [
                Command.create({'dayofweek': str(day), 'hour_from': start, 'hour_to': end})
                for day in range(5)
                for start, end in ((hour_from, 12.0), (13.25, hour_to))
            ],
        })

    @classmethod
    def _make_employee(cls, login, calendar, groups='base.group_user,hr_attendance.group_hr_attendance_own'):
        user = new_test_user(cls.env, login=login, email=f'{login}@example.com', groups=groups, tz=TZ)
        employee = cls.env['hr.employee'].create({
            'name': login,
            'user_id': user.id,
            'resource_calendar_id': calendar.id,
            'tz': TZ,
            'date_version': date(2020, 1, 1),
            'contract_date_start': date(2020, 1, 1),
        })
        return user, employee

    @classmethod
    def _setup_attendance(cls):
        cls.calendar = cls._make_calendar('BHS 08:30-18:00')
        cls.calendar_1730 = cls._make_calendar('BHS 08:30-17:30', hour_to=17.5)
        cls.user_emp, cls.employee = cls._make_employee('hat_emp', cls.calendar)
        cls.user_other, cls.employee_1730 = cls._make_employee('hat_emp1730', cls.calendar_1730)
        cls.loc_company = cls.env.ref(f'{MODULE}.bhs_attendance_location_company')
        cls.loc_home = cls.env.ref(f'{MODULE}.bhs_attendance_location_home')
        cls.loc_other = cls.env.ref(f'{MODULE}.bhs_attendance_location_other')

    @classmethod
    def _make_leave_type(cls, code='BHSHATH', validation='manager'):
        return cls.env['hr.work.entry.type'].create({
            'name': f'BHS hourly leave {code}',
            'code': code,
            'requires_allocation': False,
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
            'leave_validation_type': validation,
        })

    def _attendance(self, employee, check_in, check_out=False, **vals):
        return self.env['hr.attendance'].create({
            'employee_id': employee.id,
            'check_in': check_in,
            'check_out': check_out,
            **vals,
        })

    def _leave(self, employee, leave_type, hour_from, hour_to, day=MONDAY, name='Late arrival'):
        return self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': name,
            'employee_id': employee.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': day,
            'request_date_to': day,
            'request_hour_from': hour_from,
            'request_hour_to': hour_to,
        })
