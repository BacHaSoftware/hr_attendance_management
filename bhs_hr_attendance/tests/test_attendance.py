# -*- coding: utf-8 -*-
"""Business rules of the module.

Check in / check out through the employee action used by the systray, missing location,
late search and report, auto checkout crons (fixed times), settings.
"""
from datetime import timedelta
from unittest.mock import patch

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time
from lxml import etree

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools.safe_eval import safe_eval

from .common import MODULE, MONDAY, TZ, AttendanceCommon, utc


@tagged('post_install', '-at_install')
class TestCheckInRules(AttendanceCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_attendance()

    def test_future_check_in_rejected(self):  # create / write: string values come from the web client
        tomorrow = fields.Datetime.to_string(fields.Datetime.now() + timedelta(days=1))
        with self.assertRaisesRegex(ValidationError, 'Check-in can not later than today'):
            self.env['hr.attendance'].create({'employee_id': self.employee.id, 'check_in': tomorrow})
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 30), utc(MONDAY, 12, 0))
        with self.assertRaisesRegex(ValidationError, 'Check-in can not later than today'):
            attendance.write({'check_in': tomorrow})
        attendance.write({'check_in': fields.Datetime.to_string(utc(MONDAY, 8, 35))})
        self.assertEqual(attendance.minutes_late, 5)

    def test_employee_check_in_and_out_with_location(self):  # _bhs_attendance_action_change
        geo = {
            'location': 'Hanoi', 'latitude': 21.03, 'longitude': 105.85, 'ip_address': '10.1.2.3',
            'browser': 'chrome', 'device': 'windows', 'location_id': self.loc_home.id, 'mode': 'systray',
        }
        employee = self.employee.with_user(self.user_emp)
        attendance = employee._bhs_attendance_action_change(geo)
        self.assertEqual(attendance.attendance_location, self.loc_home)
        self.assertEqual(attendance.in_mode, 'systray')
        self.assertEqual(attendance.in_location, 'Hanoi')
        self.assertEqual(attendance.in_ip_address, '10.1.2.3')
        self.assertEqual(attendance.in_browser, 'chrome')
        self.assertEqual(attendance.in_device, 'windows')
        self.assertAlmostEqual(attendance.in_latitude, 21.03)
        self.assertFalse(attendance.check_out)
        self.assertEqual(self.employee.attendance_state, 'checked_in')

        out = employee._bhs_attendance_action_change({**geo, 'location': 'Hai Phong', 'device': 'android'})
        self.assertEqual(out, attendance)
        self.assertTrue(attendance.check_out)
        self.assertEqual(attendance.out_location, 'Hai Phong')
        self.assertEqual(attendance.out_device, 'android')
        self.assertEqual(attendance.out_mode, 'systray')
        self.assertEqual(self.employee.attendance_state, 'checked_out')

    def test_check_in_without_geo_information(self):
        employee = self.employee.with_user(self.user_emp)
        attendance = employee._bhs_attendance_action_change()
        self.assertTrue(attendance.check_in)
        employee._bhs_attendance_action_change()
        self.assertTrue(attendance.check_out)

    def test_missing_or_unknown_location_refused(self):
        """Missing or unknown location: refused with a UserError."""
        employee = self.employee.with_user(self.user_emp)
        for location_id in (False, 0, 999999999):
            with self.subTest(location_id=location_id), \
                    self.assertRaisesRegex(UserError, 'Location attendance not found'):
                employee._bhs_attendance_action_change({'location_id': location_id, 'mode': 'systray'})
        self.assertEqual(self.employee.attendance_state, 'checked_out')

    def test_check_out_without_open_attendance(self):
        self._attendance(self.employee, utc(MONDAY, 8, 30))
        self.assertEqual(self.employee.attendance_state, 'checked_in')
        Attendance = type(self.env['hr.attendance'])
        with patch.object(Attendance, 'search', return_value=self.env['hr.attendance']), \
                self.assertRaisesRegex(UserError, 'could not find corresponding check in'):
            self.employee._bhs_attendance_action_change()

    def test_is_attending(self):  # _compute_attend_status, _search_attending_employee
        self._attendance(self.employee, utc(MONDAY, 8, 30))
        self.assertTrue(self.employee.is_attending)
        self.assertFalse(self.employee_1730.is_attending)

    def test_search_is_attending(self):  # Odoo 20 normalises '= True' to "in [True]" before the search method
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 30))
        Employee = self.env['hr.employee']
        both = self.employee | self.employee_1730
        for domain, expected in (
            ([('is_attending', '=', True)], self.employee),
            ([('is_attending', '!=', False)], self.employee),
            ([('is_attending', 'in', [True])], self.employee),
            ([('is_attending', '=', False)], self.employee_1730),
            ([('is_attending', '!=', True)], self.employee_1730),
            ([('is_attending', 'not in', [True])], self.employee_1730),
        ):
            with self.subTest(domain=domain):
                self.assertEqual(Employee.search(domain + [('id', 'in', both.ids)]), expected)
        attendance.check_out = utc(MONDAY, 12, 0)
        self.assertFalse(Employee.search([('is_attending', '=', True), ('id', '=', self.employee.id)]))

    def test_default_location_is_company(self):  # field default of attendance_location
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 30), utc(MONDAY, 12, 0))
        self.assertEqual(attendance.attendance_location, self.loc_company)

    def test_overtime_hours_module_field(self):  # plain Float of the module, tracked
        field = self.env['hr.attendance']._fields['overtime_hours']
        self.assertEqual(field.type, 'float')
        self.assertFalse(field.compute)
        self.assertTrue(field.tracking)
        self.assertEqual(tuple(field._modules), (MODULE,))
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 30), utc(MONDAY, 19, 0))
        attendance.overtime_hours = 1.5
        self.assertEqual(attendance.overtime_hours, 1.5)

    def test_work_location_radius(self):  # hr.work.location.radius
        location = self.env['hr.work.location'].create({
            'name': 'BHS HAT office', 'location_type': 'office', 'address_id': self.env.company.partner_id.id,
            'radius': 50.0})
        self.assertEqual(location.radius, 50.0)
        arch = self.env['hr.work.location'].get_view(self.env.ref('hr.hr_work_location_form_view').id)['arch']
        self.assertIn('name="radius"', arch)

    def test_employee_schedule_fields(self):  # related fields of resource.calendar
        self.assertEqual(self.employee.working_hour_from, 8.5)
        self.assertEqual(self.employee.working_hour_to, 18.0)
        self.assertEqual(self.employee.break_from, 12.0)
        self.assertEqual(self.employee.break_to, 13.25)
        self.assertEqual(self.employee_1730.working_hour_to, 17.5)
        arch = self.env['resource.calendar'].get_view(self.env.ref('resource.resource_calendar_form').id)['arch']
        for name in ('hour_from', 'break_from', 'break_to', 'hour_to'):
            self.assertIn(f'name="{name}"', arch)


@tagged('post_install', '-at_install')
class TestLateReport(AttendanceCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_attendance()

    def test_search_late_attendances(self):  # _search_late_employee
        late = self._attendance(self.employee, utc(MONDAY, 8, 50), utc(MONDAY, 12, 0))
        on_time = self._attendance(self.employee, utc(MONDAY, 13, 0), utc(MONDAY, 17, 30))
        Attendance = self.env['hr.attendance']
        own = [('employee_id', '=', self.employee.id)]
        self.assertEqual(Attendance.search([('minutes_late', '>', 0), *own]), late)
        self.assertEqual(Attendance.search([('minutes_late', '>=', 20), *own]), late)
        self.assertEqual(Attendance.search([('minutes_late', '<', 1), *own]), on_time)
        self.assertEqual(Attendance.search([('minutes_late', '<=', 20), *own]), late | on_time)
        # '=' / '!=' are normalized to 'in' / 'not in' by the ORM
        self.assertEqual(Attendance.search([('minutes_late', '!=', 0), *own]), late)
        self.assertEqual(Attendance.search([('minutes_late', '=', 0), *own]), on_time)
        self.assertEqual(Attendance.search([('minutes_late', '=', 20), *own]), late)

    def test_late_attendances_action(self):  # menu Reporting > Report Late Attendances
        late = self._attendance(self.employee, utc(MONDAY, 8, 50), utc(MONDAY, 12, 0))
        on_time = self._attendance(self.employee, utc(MONDAY, 13, 0), utc(MONDAY, 17, 30))
        action = self.env.ref(f'{MODULE}.hr_attendance_action_late')
        found = self.env['hr.attendance'].search(safe_eval(action.domain))
        self.assertIn(late, found)
        self.assertNotIn(on_time, found)
        self.assertEqual(action.search_view_id, self.env.ref('hr_attendance.hr_attendance_view_filter'))

    def test_attendance_search_view_filters(self):
        """Both search view extensions of the module apply (distinct xmlids, the "Last Month" filter is kept)."""
        arch = etree.fromstring(self.env['hr.attendance'].get_view(
            self.env.ref('hr_attendance.hr_attendance_view_filter').id, 'search')['arch'])
        last_month = arch.xpath("//filter[@name='last_month']")
        self.assertEqual(len(last_month), 1)
        self.assertEqual(last_month[0].get('domain'),
                         # domain of attendance_late_time_view.xml ('%%' in the XML file is loaded as '%')
                         "[('check_in','>',(context_today()-relativedelta(months=3)).strftime('%Y-%m-01'))]")
        self.assertTrue(arch.xpath("//filter[@name='filter_active_employee']"))
        self.assertIn('work_email', arch.xpath("//field[@name='employee_id']")[0].get('filter_domain'))
        late_views = self.env['ir.model.data'].search([
            ('module', '=', MODULE), ('model', '=', 'ir.ui.view'),
            ('name', 'in', ('hr_attendance_view_filter_inherit', 'hr_attendance_view_filter_active_employee'))])
        self.assertEqual(len(late_views), 2)
        action = self.env.ref(f'{MODULE}.hr_attendance_action_late')
        self.assertIn('search_default_last_month', action.context)
        # the filter domain evaluated as the web client does it can be searched
        domain = safe_eval(last_month[0].get('domain'), {
            'context_today': lambda: fields.Date.context_today(self.env.user), 'relativedelta': relativedelta})
        self.assertRegex(domain[0][2], r'^\d{4}-\d{2}-01$')
        self.env['hr.attendance'].search(domain)

    def test_late_report_group_sum(self):
        """The late report groups by employee: the group total is the sum of the records (stored Integer)."""
        a = self._attendance(self.employee, utc(MONDAY, 8, 50), utc(MONDAY, 12, 0))
        b = self._attendance(self.employee, utc(MONDAY, 13, 30), utc(MONDAY, 17, 30))
        c = self._attendance(self.employee_1730, utc(MONDAY, 8, 40), utc(MONDAY, 12, 0))
        domain = [('id', 'in', (a | b | c).ids)]
        groups = dict(self.env['hr.attendance']._read_group(domain, ['employee_id'], ['minutes_late:sum']))
        self.assertEqual(groups[self.employee], 35)
        self.assertEqual(groups[self.employee_1730], 10)
        result = self.env['hr.attendance'].formatted_read_group(domain, ['employee_id'], ['minutes_late:sum'])
        totals = {group['employee_id'][0]: group['minutes_late:sum'] for group in result}
        self.assertEqual(totals, {self.employee.id: 35, self.employee_1730.id: 10})


@tagged('post_install', '-at_install')
class TestAutoCheckout(AttendanceCommon, TransactionCase):
    """Crons at fixed times: open attendances from Monday morning, cron run at the end of the working day."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_attendance()
        # open attendances already in the database (checked in after the frozen cron times) are out of scope
        cls.env['hr.attendance'].search([('check_out', '=', False)]).write({'check_out': fields.Datetime.now()})

    def _run(self, xmlid):
        cron = self.env.ref(f'{MODULE}.{xmlid}')
        cron.ir_actions_server_id.with_user(cron.user_id).run()

    def _assert_closed_at(self, attendance, expected):
        """Core time rules may split a closed source into regular and overtime records."""
        self.assertTrue(attendance.check_out)
        self.assertFalse(self.env['hr.attendance'].search([
            ('employee_id', '=', attendance.employee_id.id), ('check_out', '=', False),
        ]))
        self.assertTrue(self.env['hr.attendance'].search([
            ('employee_id', '=', attendance.employee_id.id), ('check_out', '=', expected),
        ]))

    def test_cron_by_working_time(self):  # auto_checkout_by_working_time
        att = self._attendance(self.employee, utc(MONDAY, 8, 30))
        att_1730 = self._attendance(self.employee_1730, utc(MONDAY, 8, 30))
        with freeze_time(utc(MONDAY, 17, 30)):
            self._run('bhs_ir_cron_data_checkout_17h30')
        self.assertFalse(att.check_out)
        self._assert_closed_at(att_1730, utc(MONDAY, 17, 30))
        with freeze_time(utc(MONDAY, 18, 0)):
            self._run('bhs_ir_cron_data_checkout_18h00')
        self._assert_closed_at(att, utc(MONDAY, 18, 0))

    def test_cron_closes_all(self):  # auto_checkout
        att = self._attendance(self.employee, utc(MONDAY, 8, 30))
        att_1730 = self._attendance(self.employee_1730, utc(MONDAY, 8, 30))
        with freeze_time(utc(MONDAY, 23, 0)):
            self._run('bhs_ir_cron_data_checkout_6h')
        self._assert_closed_at(att, utc(MONDAY, 23, 0))
        self._assert_closed_at(att_1730, utc(MONDAY, 23, 0))

    def test_all_module_crons_run(self):
        cron_ids = self.env['ir.model.data'].search([
            ('module', '=', MODULE), ('model', '=', 'ir.cron')]).mapped('res_id')
        self.assertEqual(len(cron_ids), 3)
        for cron in self.env['ir.cron'].browse(cron_ids):
            with self.subTest(cron=cron.cron_name):
                cron.ir_actions_server_id.with_user(cron.user_id).run()

    def test_cron_errors_are_logged(self):
        self._attendance(self.employee, utc(MONDAY, 8, 30))
        Attendance = type(self.env['hr.attendance'])
        with patch.object(Attendance, 'write', side_effect=UserError('boom')):
            for method, args in (('auto_checkout', ()), ('auto_checkout_by_working_time', (18.0,))):
                with self.subTest(method=method), self.assertLogs(f'odoo.addons.{MODULE}', level='ERROR'):
                    getattr(self.env['hr.attendance'], method)(*args)

    def test_cron_skips_bad_record(self):
        """One attendance that cannot be closed (check-in after the cron time) does not block the others."""
        _user, employee_1730b = self._make_employee('hat_emp1730b', self.calendar_1730)
        good = self._attendance(self.employee, utc(MONDAY, 8, 30))
        good_1730 = self._attendance(self.employee_1730, utc(MONDAY, 8, 30))
        # datetime value: the module check on future check-ins only applies to strings from the web client
        bad = self._attendance(employee_1730b, utc(MONDAY + timedelta(days=1), 8, 30))
        with freeze_time(utc(MONDAY, 17, 30)), self.assertLogs(f'odoo.addons.{MODULE}', level='ERROR'):
            self._run('bhs_ir_cron_data_checkout_17h30')
        self._assert_closed_at(good_1730, utc(MONDAY, 17, 30))
        self.assertFalse(good.check_out)
        self.assertFalse(bad.check_out)
        with freeze_time(utc(MONDAY, 23, 0)), self.assertLogs(f'odoo.addons.{MODULE}', level='ERROR'):
            self._run('bhs_ir_cron_data_checkout_6h')
        self._assert_closed_at(good, utc(MONDAY, 23, 0))
        self.assertFalse(bad.check_out)

    def test_cron_by_working_time_tolerance(self):
        """Working hours are floats (17:30 = 17.5): a value off by float noise still matches, the next minute not."""
        att_1730 = self._attendance(self.employee_1730, utc(MONDAY, 8, 30))
        Attendance = self.env['hr.attendance']
        with freeze_time(utc(MONDAY, 17, 30)):
            Attendance.auto_checkout_by_working_time(17.49)  # 17:29.4, another minute
            self.assertFalse(att_1730.check_out)
            Attendance.auto_checkout_by_working_time(17.5 - 1e-9)
        self._assert_closed_at(att_1730, utc(MONDAY, 17, 30))

    def test_employee_cannot_check_out_everybody(self):
        """Escalation: the cron methods are public (RPC) and write every open attendance with sudo()."""
        att_other = self._attendance(self.employee_1730, utc(MONDAY, 8, 30))
        officer = new_test_user(self.env, login='hat_officer_cron', email='hat_officer_cron@example.com', tz=TZ,
                                groups='base.group_user,hr_attendance.group_hr_attendance_officer')
        for user in (self.user_emp, officer):
            Attendance = self.env['hr.attendance'].with_user(user)
            with self.subTest(user=user.login):
                with self.assertRaises(AccessError):
                    Attendance.auto_checkout()
                with self.assertRaises(AccessError):
                    Attendance.auto_checkout_by_working_time(17.5)
        self.assertFalse(att_other.check_out)
        admin = new_test_user(self.env, login='hat_admin_cron', email='hat_admin_cron@example.com', tz=TZ,
                              groups='base.group_user,base.group_system')
        self.env['hr.attendance'].with_user(admin).auto_checkout_by_working_time(17.5)
        self.assertTrue(att_other.check_out)

    def test_helpers_not_callable_over_rpc(self):
        """The helpers of the late computation search attendances of any employee with sudo(): private in 20."""
        Attendance = self.env['hr.attendance']
        for name in ('get_old_attendance', 'check_attendance_timeoff', 'calculate_minutes_late',
                     'string_hour_to_utc_datetime'):
            with self.subTest(name=name):
                self.assertFalse(hasattr(Attendance, name))


@tagged('post_install', '-at_install')
class TestSettings(TransactionCase):

    def test_settings_roundtrip(self):  # get_values, set_values
        Settings = self.env['res.config.settings']
        icp = self.env['ir.config_parameter'].sudo()
        Settings.create({'whitelist_ip': "['117.6.134.241']", 'list_dynamic_ip': "['117.6.134.xxx']"}).execute()
        self.assertEqual(icp.get_str('whitelist_ip'), "['117.6.134.241']")
        self.assertEqual(icp.get_str('list_dynamic_ip'), "['117.6.134.xxx']")
        settings = Settings.create({})
        self.assertEqual(settings.whitelist_ip, "['117.6.134.241']")
        self.assertEqual(settings.list_dynamic_ip, "['117.6.134.xxx']")

        Settings.create({'whitelist_ip': False, 'list_dynamic_ip': False}).execute()
        self.assertNotIn(icp.get_str('whitelist_ip'), ('False', 'None'))
        self.assertNotIn(icp.get_str('list_dynamic_ip'), ('False', 'None'))

    def test_settings_empty_when_not_configured(self):
        """No IP configured: the fields are empty, not the text "[]"."""
        icp = self.env['ir.config_parameter'].sudo()
        icp.set_str('whitelist_ip', None)
        icp.set_str('list_dynamic_ip', None)
        values = self.env['res.config.settings'].get_values()
        self.assertIs(values['whitelist_ip'], False)
        self.assertIs(values['list_dynamic_ip'], False)
        settings = self.env['res.config.settings'].create({})
        self.assertIs(settings.whitelist_ip, False)
        self.assertIs(settings.list_dynamic_ip, False)

    def test_settings_view_has_ip_blocks(self):
        arch = self.env['res.config.settings'].get_view(self.env.ref('base.res_config_settings_view_form').id)['arch']
        self.assertIn('name="whitelist_ip"', arch)
        self.assertIn('name="list_dynamic_ip"', arch)
