# -*- coding: utf-8 -*-
"""Routes of the systray (real HTTP requests: the IP check reads REMOTE_ADDR = 127.0.0.1 of the test request).

No real geolocation / GeoIP service: coordinates come from the request, GeoIP is the local (empty) database.
"""

from odoo.tests import HttpCase, JsonRpcException, tagged
from odoo.tools import mute_logger

from .common import AttendanceCommon

CHECK_IN_OUT = '/bhs_hr_attendance/systray_check_in_out'
USER_DATA = '/bhs_hr_attendance/attendance_user_data'
POSITION = {'latitude': 21.0285, 'longitude': 105.8542}


@tagged('post_install', '-at_install')
class TestSystrayHttp(AttendanceCommon, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_attendance()
        cls.user_emp.write({'restrict_attendance': True})
        cls.icp = cls.env['ir.config_parameter'].sudo()

    def _check_in_out(self, location, **position):
        return self.make_jsonrpc_request(CHECK_IN_OUT, {**(position or POSITION), 'id_location': location.id})

    def _open_attendance(self):
        return self.env['hr.attendance'].search([('employee_id', '=', self.employee.id), ('check_out', '=', False)])

    def _set_ips(self, whitelist, dynamic):
        self.icp.set_str('whitelist_ip', whitelist)
        self.icp.set_str('list_dynamic_ip', dynamic)

    def test_user_data(self):  # user_attendance_data, _get_employee_attendance_response
        self.authenticate(self.user_emp.login, self.user_emp.login)
        data = self.make_jsonrpc_request(USER_DATA, {})
        self.assertEqual(data['id'], self.employee.id)
        self.assertEqual(data['attendance_state'], 'checked_out')
        self.assertEqual(data['working_hour_from'], 8.5)
        self.assertEqual(data['working_hour_to'], 18.0)
        self.assertEqual(data['break_from'], 12.0)
        self.assertEqual(data['break_to'], 13.25)
        self.assertIn('display_systray', data)
        self.assertEqual(data['attendance']['minutes_late'], 0)

    def test_user_data_late_minutes_of_last_attendance(self):
        self._set_ips("['127.0.0.1']", None)
        self.authenticate(self.user_emp.login, self.user_emp.login)
        self._check_in_out(self.loc_company)
        attendance = self._open_attendance()
        attendance.minutes_late = 25
        data = self.make_jsonrpc_request(USER_DATA, {})
        self.assertEqual(data['attendance_state'], 'checked_in')
        self.assertEqual(data['attendance']['minutes_late'], 25)

    def test_check_in_then_check_out_whitelisted(self):  # systray_attendance
        self._set_ips("['117.6.134.241', '127.0.0.1']", None)
        self.authenticate(self.user_emp.login, self.user_emp.login)
        response = self._check_in_out(self.loc_company)
        attendance = self._open_attendance()
        self.assertEqual(attendance.attendance_location, self.loc_company)
        self.assertEqual(attendance.in_mode, 'systray')
        self.assertAlmostEqual(attendance.in_latitude, 21.0285)
        self.assertEqual(attendance.in_ip_address, '127.0.0.1')
        self.assertEqual(response['attendance_state'], 'checked_in')

        response = self._check_in_out(self.loc_company)
        self.assertTrue(attendance.check_out)
        self.assertEqual(attendance.out_mode, 'systray')
        self.assertAlmostEqual(attendance.out_longitude, 105.8542)
        self.assertEqual(response['attendance_state'], 'checked_out')

    @mute_logger('odoo.http')  # the AccessError returned to the client is logged as a warning
    def test_restricted_ip_not_whitelisted(self):  # IP restriction -> UserError (AccessError)
        self._set_ips("['117.6.134.241']", "['117.6.135.xxx']")
        self.authenticate(self.user_emp.login, self.user_emp.login)
        with self.assertRaises(JsonRpcException) as caught:
            self._check_in_out(self.loc_company)
        self.assertEqual(str(caught.exception), 'odoo.exceptions.AccessError')
        self.assertFalse(self._open_attendance())

    @mute_logger('odoo.http')
    def test_restricted_ip_unset_params_refused(self):
        self._set_ips(None, None)
        self.authenticate(self.user_emp.login, self.user_emp.login)
        with self.assertRaises(JsonRpcException):
            self._check_in_out(self.loc_company)
        self.assertFalse(self._open_attendance())

    @mute_logger('odoo.http', 'odoo.addons.bhs_hr_attendance.models.hr_employee')  # '10.127.0.0.xxx' is invalid
    def test_restricted_ip_substring_refused(self):
        """Exact match per entry, not a substring test of the setting text (127.0.0.1 vs 127.0.0.10)."""
        for whitelist, dynamic in (("['127.0.0.10']", None), (None, "['10.127.0.0.xxx']"),
                                   ("127.0.0.11, 127.0.0.12", "['127.0.1.xxx']")):
            with self.subTest(whitelist=whitelist, dynamic=dynamic):
                self._set_ips(whitelist, dynamic)
                self.authenticate(self.user_emp.login, self.user_emp.login)
                with self.assertRaises(JsonRpcException) as caught:
                    self._check_in_out(self.loc_company)
                self.assertEqual(str(caught.exception), 'odoo.exceptions.AccessError')
                self.assertFalse(self._open_attendance())

    def test_restricted_ip_accepted_entries(self):
        """Whitelist: IPv4 or CIDR; dynamic IP: prefix of three octets, with or without '.xxx'."""
        for whitelist, dynamic in (("['127.0.0.1']", None), ("127.0.0.0/8", None), (None, "['127.0.0.xxx']"),
                                   (None, "['127.0.0']"), ("['117.6.134.241']", "['117.6.135.xxx', '127.0.0.xxx']"),
                                   # dynamic: a full address stands for its /24, CIDR entries are kept
                                   (None, "['127.0.0.5']"), (None, "['127.0.0.0/24']")):
            with self.subTest(whitelist=whitelist, dynamic=dynamic):
                self._set_ips(whitelist, dynamic)
                self.authenticate(self.user_emp.login, self.user_emp.login)
                self._check_in_out(self.loc_company)
                attendance = self._open_attendance()
                self.assertTrue(attendance)
                attendance.unlink()

    def test_restricted_user_other_location_not_checked(self):
        self._set_ips(None, None)
        self.authenticate(self.user_emp.login, self.user_emp.login)
        self._check_in_out(self.loc_home)
        self.assertEqual(self._open_attendance().attendance_location, self.loc_home)

    def test_unrestricted_user_not_checked(self):
        self._set_ips(None, None)
        self.authenticate(self.user_other.login, self.user_other.login)
        self.make_jsonrpc_request(CHECK_IN_OUT, {**POSITION, 'id_location': self.loc_company.id})
        self.assertEqual(self.employee_1730.attendance_state, 'checked_in')

    @mute_logger('odoo.http')
    def test_missing_location_refused(self):  # missing location -> UserError
        self._set_ips("['127.0.0.1']", None)
        self.authenticate(self.user_emp.login, self.user_emp.login)
        for params in ({**POSITION}, {**POSITION, 'id_location': 999999999}):
            with self.subTest(params=params), self.assertRaises(JsonRpcException) as caught:
                self.make_jsonrpc_request(CHECK_IN_OUT, params)
            self.assertEqual(str(caught.exception), 'odoo.exceptions.UserError')
        self.assertFalse(self._open_attendance())

    def test_invalid_client_coordinates_ignored(self):
        """Client coordinates must be numbers, latitude in [-90, 90], longitude in [-180, 180];
        otherwise they are ignored and the GeoIP position (none in tests) is used."""
        self._set_ips("['127.0.0.1']", None)
        self.authenticate(self.user_emp.login, self.user_emp.login)
        for position in ({'latitude': 'abc', 'longitude': 105.85}, {'latitude': 91, 'longitude': 105.85},
                         {'latitude': 21.03, 'longitude': -180.5}, {'latitude': True, 'longitude': True}):
            with self.subTest(position=position):
                self._check_in_out(self.loc_home, **position)
                attendance = self._open_attendance()
                self.assertEqual((attendance.in_latitude, attendance.in_longitude), (0.0, 0.0))
                attendance.unlink()
        self._check_in_out(self.loc_home, latitude=-90, longitude=180)
        attendance = self._open_attendance()
        self.assertEqual((attendance.in_latitude, attendance.in_longitude), (-90.0, 180.0))

    def test_public_cannot_call_routes(self):  # public route -> login
        for route in (CHECK_IN_OUT, USER_DATA):
            with self.subTest(route=route), self.assertRaises(JsonRpcException) as caught:
                self.make_jsonrpc_request(route, {'id_location': self.loc_company.id})
            self.assertEqual(str(caught.exception), 'odoo.http.session.SessionExpiredException')
        self.assertFalse(self._open_attendance())

    def test_cross_site_form_post_refused(self):
        """CSRF: the check-in route is a jsonrpc route (JSON body only); a cross-site form post never reaches it."""
        self._set_ips("['127.0.0.1']", None)
        self.authenticate(self.user_emp.login, self.user_emp.login)
        response = self.url_open(CHECK_IN_OUT, data={'id_location': self.loc_home.id},
                                 headers={'Content-Type': 'application/x-www-form-urlencoded'})
        self.assertNotEqual(response.status_code, 200)
        self.assertFalse(self._open_attendance())
        routing = self._endpoint_routing(CHECK_IN_OUT)
        self.assertEqual(routing['type'], 'jsonrpc')
        self.assertEqual(routing['auth'], 'user')
        self.assertNotIn('csrf_token', routing)

    def _endpoint_routing(self, url):
        urls = self.env['ir.http'].routing_map().bind('')
        endpoint, _args = urls.match(url, method='POST')
        return endpoint.routing

    def test_core_systray_urls_served_by_the_module(self):
        """The module methods have the names of the core methods: their routes replace the core URLs."""
        self.assertEqual(self._endpoint_routing(USER_DATA)['routes'], [USER_DATA])
        urls = self.env['ir.http'].routing_map().bind('')
        for core_url in ('/hr_attendance/systray_check_in_out', '/hr_attendance/attendance_user_data'):
            with self.subTest(url=core_url):
                endpoint, _args = urls.match(core_url, method='POST')
                # only the generic kiosk route /hr_attendance/<token> of core matches these URLs now
                self.assertNotIn(core_url, endpoint.routing['routes'])
