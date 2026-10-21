# -*- coding: utf-8 -*-
"""Access rights after the move to ir.access (Odoo 20), per role: system administrator, attendance
officer / manager, employee (own attendances), direct manager, portal."""
from lxml import etree

from odoo.exceptions import AccessError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

from .common import MODULE, MONDAY, TZ, AttendanceCommon, utc


def employee_field_leaks(env, module):
    """Stored hr.employee fields of the module readable by nobody outside HR (core 20 reads employees as the user)."""
    public = env['hr.employee.public']._fields
    return sorted(name for name, field in env['hr.employee']._fields.items()
                  if module in (getattr(field, '_modules', None) or ()) and field.store and field.column_type
                  and not field.groups and name not in public)


@tagged('post_install', '-at_install')
class TestAccess20(AttendanceCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_attendance()
        cls.admin = new_test_user(cls.env, login='hat_admin', email='hat_admin@example.com', tz=TZ,
                                  groups='base.group_user,base.group_system')
        cls.attendance_manager = new_test_user(
            cls.env, login='hat_att_manager', email='hat_att_manager@example.com', tz=TZ,
            groups='base.group_user,hr_attendance.group_hr_attendance_manager')
        cls.attendance_officer = new_test_user(
            cls.env, login='hat_att_officer', email='hat_att_officer@example.com', tz=TZ,
            groups='base.group_user,hr_attendance.group_hr_attendance_user')
        # officer "Manage attendances": only the attendances of the employees he manages
        cls.direct_manager, cls.manager_employee = cls._make_employee(
            'hat_direct_manager', cls.calendar, groups='base.group_user,hr_attendance.group_hr_attendance_officer')
        cls.employee.parent_id = cls.manager_employee
        cls.employee.attendance_manager_id = cls.direct_manager
        cls.portal = new_test_user(cls.env, login='hat_portal', email='hat_portal@example.com',
                                   groups='base.group_portal')
        cls.att_emp = cls.env['hr.attendance'].create({
            'employee_id': cls.employee.id, 'check_in': utc(MONDAY, 8, 50), 'check_out': utc(MONDAY, 12, 0)})
        cls.att_other = cls.env['hr.attendance'].create({
            'employee_id': cls.employee_1730.id, 'check_in': utc(MONDAY, 8, 40), 'check_out': utc(MONDAY, 12, 0)})

    # --- hr.attendance.location: read for internal users, write for system and attendance administrators

    def test_employee_reads_locations(self):
        locations = self.env['hr.attendance.location'].with_user(self.user_emp).search([])
        self.assertIn(self.loc_company, locations)
        self.assertIn(self.loc_home, locations)
        self.assertTrue(locations.read(['code', 'name', 'loc_class_name', 'main_location']))

    def test_cannot_write_create_unlink_location(self):
        for user in (self.user_emp, self.attendance_officer, self.direct_manager):
            with self.subTest(user=user.login):
                with self.assertRaises(AccessError):
                    self.loc_company.with_user(user).write({'main_location': False})
                with self.assertRaises(AccessError):
                    self.env['hr.attendance.location'].with_user(user).create({'code': 'X', 'name': 'X'})
                with self.assertRaises(AccessError):
                    self.loc_home.with_user(user).unlink()
        self.assertTrue(self.loc_company.main_location)

    def test_portal_has_no_location_access(self):
        with self.assertRaises(AccessError):
            self.env['hr.attendance.location'].with_user(self.portal).search([])

    def test_admin_manages_locations(self):
        # the attendance administrator owns the Attendance Location Config menu
        for user in (self.admin, self.attendance_manager):
            with self.subTest(user=user.login):
                location = self.env['hr.attendance.location'].with_user(user).create(
                    {'code': f'Branch {user.login}', 'name': 'Branch'})
                location.write({'main_location': True})
                location.unlink()
                self.assertFalse(location.exists())

    # --- hr.attendance with the module fields

    def test_employee_reads_and_creates_own_attendance(self):
        own = self.env['hr.attendance'].with_user(self.user_emp).search([])
        self.assertEqual(own, self.att_emp)
        values = own.read(['minutes_late', 'attendance_location', 'time_check_in', 'in_device'])[0]
        self.assertEqual(values['minutes_late'], 20)
        attendance = self.env['hr.attendance'].with_user(self.user_emp).create({
            'employee_id': self.employee.id,
            'check_in': utc(MONDAY, 13, 25),
            'attendance_location': self.loc_home.id,
        })
        self.assertEqual(attendance.minutes_late, 10)

    def test_employee_cannot_read_or_write_others_attendance(self):
        with self.assertRaises(AccessError):
            self.att_other.with_user(self.user_emp).read(['minutes_late'])
        with self.assertRaises(AccessError):
            self.att_other.with_user(self.user_emp).write({'overtime_hours': 5})
        with self.assertRaises(AccessError):
            self.env['hr.attendance'].with_user(self.user_emp).create({
                'employee_id': self.employee_1730.id, 'check_in': utc(MONDAY, 13, 25)})
        self.assertEqual(self.att_other.overtime_hours, 0)

    def test_direct_manager_reads_team_attendance(self):
        visible = self.env['hr.attendance'].with_user(self.direct_manager).search([])
        self.assertIn(self.att_emp, visible)
        self.assertNotIn(self.att_other, visible)

    def test_attendance_officer_and_manager_read_all(self):
        for user in (self.attendance_officer, self.attendance_manager):
            with self.subTest(user=user.login):
                visible = self.env['hr.attendance'].with_user(user).search([])
                self.assertIn(self.att_emp, visible)
                self.assertIn(self.att_other, visible)
                self.assertEqual(self.att_other.with_user(user).minutes_late, 10)
        self.att_other.with_user(self.attendance_manager).write({'overtime_hours': 1.0})
        self.assertEqual(self.att_other.overtime_hours, 1.0)

    def test_portal_cannot_read_attendance(self):
        with self.assertRaises(AccessError):
            self.env['hr.attendance'].with_user(self.portal).search([])

    # --- hr.employee / res.users fields of the module

    def test_module_employee_fields_not_leaking(self):
        self.assertFalse(employee_field_leaks(self.env, MODULE))

    def test_is_late_hr_only(self):  # is_late (stored, no business code): HR users only
        hr_user = new_test_user(self.env, login='hat_hr', email='hat_hr@example.com', tz=TZ,
                                groups='base.group_user,hr.group_hr_user')
        self.employee.with_user(hr_user).write({'is_late': True})
        self.assertTrue(self.employee.with_user(hr_user).is_late)
        with self.assertRaises(AccessError):
            self.employee_1730.with_user(self.user_emp).read(['is_late'])

    def test_restrict_attendance_on_user_form(self):
        """The checkbox is a field of the user form, not nested in the hidden partner_id many2one."""
        arch = etree.fromstring(self.env['res.users'].get_views(
            [(self.env.ref('base.view_users_form').id, 'form')])['views']['form']['arch'])
        nodes = arch.xpath("//field[@name='restrict_attendance']")
        self.assertEqual(len(nodes), 1)
        self.assertFalse(nodes[0].xpath('ancestor::field'))
        with Form(self.user_emp.with_user(self.admin), view='base.view_users_form') as form:
            form.restrict_attendance = True
        self.assertTrue(self.user_emp.restrict_attendance)

    def test_employee_cannot_lift_own_restriction(self):
        self.user_emp.write({'restrict_attendance': True})
        with self.assertRaises(AccessError):
            self.user_emp.with_user(self.user_emp).write({'restrict_attendance': False})
        self.assertTrue(self.user_emp.restrict_attendance)
