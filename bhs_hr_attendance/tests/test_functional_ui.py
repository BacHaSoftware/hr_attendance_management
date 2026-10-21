# -*- coding: utf-8 -*-
"""UI-level tests.

- Hoot unit tests of the systray component (static/tests/attendance_menu.test.js), run in headless Chrome.
- Browser tours: an employee checks in / out from the systray; the attendance administrator saves the IP settings.
- Odoo's clickbot clicks every menu of the Attendances app, switches views, opens forms, creates records and clicks
  filters for the attendance administrator, officer and employee roles. Runs only when invoked explicitly (slow):
  $T test --db <test db> --clickbot bhs_hr_attendance
"""
from odoo.addons.web.tests.test_js import HootCommon, unit_test_error_checker
from odoo.tests import HttpCase, tagged

from .common import MODULE, MONDAY, TZ, AttendanceCommon, utc

APPS: list[str] = ['hr_attendance.menu_hr_attendance_root']
ROLES = {
    'click_hat_manager': ['base.group_user', 'base.default_user_group', 'hr_attendance.group_hr_attendance_manager'],
    'click_hat_officer': ['base.group_user', 'base.default_user_group', 'hr_attendance.group_hr_attendance_user'],
    'click_hat_employee': ['base.group_user', 'base.default_user_group', 'base.group_user_regular'],
}


@tagged('post_install', '-at_install')
class TestAttendanceMenuHoot(HootCommon):

    def test_hoot_attendance_menu(self):
        test_id = self._generate_hash(f'@{MODULE}')
        self.browser_js(f'/web/tests?headless&loglevel=2&preset=desktop&timeout=15000&id={test_id}', "", "",
                        login='admin', timeout=900, success_signal="[HOOT] Test suite succeeded",
                        error_checker=unit_test_error_checker)


class ClickbotMixin(AttendanceCommon):
    module = MODULE

    def _make_user(self, login, groups):
        group_ids = [self.env.ref(g).id for g in groups]
        existing = self.env['res.users'].search([('login', '=', login)])
        if existing:
            # login already exists (previous run): RESET the role's groups and password
            existing.write({'group_ids': [(6, 0, group_ids)], 'password': login})
            return existing
        return self.env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login, 'password': login, 'email': f'{login}@click.example.com', 'tz': TZ,
            'group_ids': [(6, 0, group_ids)],
        })

    def _make_role_employee(self, user, calendar):
        employee = user.employee_id or self.env['hr.employee'].create({
            'name': user.name, 'user_id': user.id, 'tz': TZ})
        employee.write({'resource_calendar_id': calendar.id, 'attendance_manager_id': self.manager_user.id})
        return employee

    def run_clickbot(self, roles, apps=APPS):
        for login in roles:
            user = self.role_users[login]
            visible = self.env['ir.ui.menu'].with_user(user)._visible_menu_ids()
            for xmlid in apps:
                if self.env.ref(xmlid).id not in visible:
                    continue  # this role does not see the app: nothing to click
                with self.subTest(role=login, app=xmlid):
                    self.browser_js(
                        '/odoo',
                        "odoo.loader.modules.get('@web/webclient/clickbot/clickbot_loader')"
                        f".startClickEverywhere({{ xmlId: '{xmlid}', logger: true }});",
                        login=login, timeout=1800, success_signal='clickbot test succeeded')


@tagged('click_all', 'post_install', '-at_install', '-standard')
class TestFunctionalUI(ClickbotMixin, HttpCase):

    def _seed_data(self):
        calendar = self._make_calendar('Clickbot 08:30-18:00')
        for user in self.role_users.values():
            employee = self._make_role_employee(user, calendar)
            self._attendance(employee, utc(MONDAY, 8, 50), utc(MONDAY, 12, 0),
                             attendance_location=self.env.ref(f'{MODULE}.bhs_attendance_location_company').id)
            self._attendance(employee, utc(MONDAY, 13, 30), utc(MONDAY, 17, 30),
                             attendance_location=self.env.ref(f'{MODULE}.bhs_attendance_location_home').id)
        # Locations are read-only for attendance administrators (write: base.group_system) and the action
        # only has an editable list view: the clickbot opens a form when clicking a read-only row.
        self.env.ref(f'{MODULE}.hr_attendance_location_action').write({'view_mode': 'list,form'})

    def test_clickbot_module_apps(self):
        self.role_users = {login: self._make_user(login, groups) for login, groups in ROLES.items()}
        self.manager_user = self.role_users['click_hat_manager']
        self._seed_data()
        self.run_clickbot(ROLES)


@tagged('post_install', '-at_install')
class TestAttendanceTour(ClickbotMixin, HttpCase):
    """Main flows through a real browser."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_attendance()

    def test_employee_check_in_check_out_systray(self):
        self.start_tour('/odoo', 'bhs_hat_systray_tour', login=self.user_emp.login)
        attendance = self.env['hr.attendance'].search([('employee_id', '=', self.employee.id)])
        self.assertEqual(len(attendance), 1)
        self.assertEqual(attendance.attendance_location, self.loc_company)
        self.assertEqual(attendance.in_mode, 'systray')
        self.assertAlmostEqual(attendance.in_latitude, 21.0285)
        self.assertAlmostEqual(attendance.out_longitude, 105.8542)
        self.assertTrue(attendance.check_out)

    def test_admin_saves_ip_settings(self):
        admin = self._make_user('tour_hat_admin', ['base.group_user', 'base.group_system',
                                                   'hr_attendance.group_hr_attendance_manager'])
        self.start_tour('/odoo/settings#hr_attendance', 'bhs_hat_ip_settings_tour', login=admin.login)
        icp = self.env['ir.config_parameter'].sudo()
        self.assertEqual(icp.get_str('whitelist_ip'), "['117.6.134.241']")
        self.assertEqual(icp.get_str('list_dynamic_ip'), "['117.6.135.xxx']")
