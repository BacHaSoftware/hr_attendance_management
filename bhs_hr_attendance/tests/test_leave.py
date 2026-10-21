# -*- coding: utf-8 -*-
"""Time off: approval links the attendances of the day and notifies the followers, the module
checks run before the core approval, core access of the description."""
from datetime import datetime, timedelta
from unittest.mock import patch

from lxml import etree

from odoo.addons.hr_holidays.models.hr_leave import HrLeave as CoreHrLeave
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from .common import MODULE, MONDAY, TZ, AttendanceCommon, utc


@tagged('post_install', '-at_install')
class TestLeaveApproval(AttendanceCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_attendance()
        cls.leave_type = cls._make_leave_type(code='BHSHATHR', validation='hr')
        cls.hr_manager = new_test_user(
            cls.env, login='hat_holidays_manager', email='hat_holidays_manager@example.com', tz=TZ,
            groups='base.group_user,hr_holidays.group_hr_holidays_manager')
        cls.follower = cls.env['res.partner'].create({'name': 'HAT follower', 'email': 'hat_follower@example.com'})

    def test_approve_links_attendances_and_notifies_followers(self):
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 43))
        self.assertEqual(attendance.minutes_late, 13)
        leave = self._leave(self.employee, self.leave_type, 8.5, 8.75)
        leave.message_subscribe(partner_ids=self.follower.ids)
        self.assertEqual(leave.state, 'confirm')

        leave.with_user(self.hr_manager).action_approve()

        self.assertEqual(leave.state, 'validate')
        self.assertEqual(attendance.attendance_time_off, leave)
        self.assertIn(attendance, leave.attendance_ids)
        self.assertIn(leave, attendance.attendance_time_off_ids)
        self.assertEqual(attendance.minutes_late, 0)
        message = leave.message_ids.filtered(lambda m: 'has been approved' in (m.subject or ''))
        self.assertEqual(len(message), 1)
        self.assertEqual(message.author_id, self.hr_manager.partner_id)
        self.assertIn(self.follower, message.partner_ids)
        self.assertIn(self.follower, message.notification_ids.res_partner_id)

    def test_approve_runs_core_approval(self):
        """The module keeps its checks, then calls super()."""
        leave = self._leave(self.employee, self.leave_type, 8.5, 8.75)
        with patch.object(CoreHrLeave, 'action_approve', autospec=True,
                          side_effect=CoreHrLeave.action_approve) as core_approve:
            leave.with_user(self.hr_manager).action_approve()
        core_approve.assert_called_once()
        self.assertEqual(leave.state, 'validate')

    def test_two_steps_approval_not_notified_before_validation(self):
        leave_type = self._make_leave_type(code='BHSHATBOTH', validation='both')
        # time off approver of the employee, not a time off officer: first approval only
        approver = new_test_user(self.env, login='hat_leave_approver', email='hat_leave_approver@example.com', tz=TZ,
                                 groups='base.group_user')
        self.employee.leave_manager_id = approver
        leave = self._leave(self.employee, leave_type, 8.5, 8.75)
        leave.with_user(approver).action_approve()
        self.assertEqual(leave.state, 'validate1')
        self.assertFalse(leave.message_ids.filtered(lambda m: 'has been approved' in (m.subject or '')))

    def test_employee_cannot_approve(self):
        leave = self._leave(self.employee_1730, self.leave_type, 8.5, 8.75)
        with self.assertRaisesRegex(UserError, 'You cannot approve this leave'):
            leave.with_user(self.user_emp).action_approve()
        self.assertEqual(leave.state, 'confirm')


@tagged('post_install', '-at_install')
class TestLeaveDescription(AttendanceCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_attendance()
        cls.leave_type = cls._make_leave_type(code='BHSHATDESC')

    def test_private_name_keeps_core_20_definition(self):
        field = self.env['hr.leave']._fields['private_name']
        self.assertEqual(field.groups, 'hr_holidays.group_hr_holidays_responsible')
        self.assertFalse(field.required)
        self.assertNotIn(MODULE, field._modules)

    def test_leave_without_description_from_code(self):
        """Only the forms require the description, not the ORM."""
        leave = self._leave(self.employee, self.leave_type, 8.5, 8.75, name=False)
        self.assertTrue(leave.exists())

    def test_forms_require_the_description(self):
        for xmlid in ('hr_holidays.hr_leave_view_form', 'hr_holidays.hr_leave_view_form_manager',
                      'hr_holidays.hr_leave_view_form_dashboard'):
            with self.subTest(view=xmlid):
                arch = etree.fromstring(self.env['hr.leave'].get_view(self.env.ref(xmlid).id)['arch'])
                name = arch.xpath("//field[@name='name']")
                self.assertTrue(name)
                self.assertEqual(name[0].get('required'), 'True')

    def test_list_description_width(self):
        arch = etree.fromstring(self.env['hr.leave'].get_view(
            self.env.ref('hr_holidays.hr_leave_view_tree').id)['arch'])
        self.assertEqual(arch.xpath("//field[@name='name']")[0].get('width'), '250px')


@tagged('post_install', '-at_install')
class TestLeaveAttendanceLinks(AttendanceCommon, TransactionCase):
    """Validated leaves are linked to the attendances of their local days, on every path that validates them."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_attendance()
        cls.leave_type = cls._make_leave_type(code='BHSHATLNK', validation='hr')
        cls.day_type = cls.env['hr.work.entry.type'].create({
            'name': 'BHS day leave BHSHATDAY',
            'code': 'BHSHATDAY',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
            'leave_validation_type': 'hr',
        })
        cls.hr_manager = new_test_user(
            cls.env, login='hat_links_manager', email='hat_links_manager@example.com', tz=TZ,
            groups='base.group_user,hr_holidays.group_hr_holidays_manager')

    def _approve(self, leave):
        leave.with_user(self.hr_manager).action_approve()
        self.assertEqual(leave.state, 'validate')
        return leave

    def _assert_linked(self, attendance, leave):
        self.assertIn(leave, attendance.attendance_time_off_ids)
        self.assertIn(attendance, leave.attendance_ids)
        self.assertTrue(attendance.attendance_time_off)

    def test_create_links_multi_day_leave(self):
        tuesday = MONDAY + timedelta(days=1)
        leave = self._approve(self.env['hr.leave'].with_context(leave_fast_create=True).create({
            'name': 'Two days off',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.day_type.id,
            'request_date_from': MONDAY,
            'request_date_to': tuesday,
        }))
        attendance = self._attendance(self.employee, utc(tuesday, 8, 43))
        self._assert_linked(attendance, leave)
        self.assertEqual(attendance.attendance_time_off, leave)

    def test_create_links_on_local_day(self):
        """06:30 in UTC+7 is the previous day in UTC: the leave of the local day is linked."""
        leave = self._approve(self._leave(self.employee, self.leave_type, 8.5, 8.75))
        attendance = self._attendance(self.employee, utc(MONDAY, 6, 30))
        self.assertEqual(attendance.check_in.date(), MONDAY - timedelta(days=1))
        self._assert_linked(attendance, leave)

    def test_create_links_every_leave_of_the_day(self):
        morning = self._approve(self._leave(self.employee, self.leave_type, 8.5, 8.75))
        afternoon = self._approve(self._leave(self.employee, self.leave_type, 14.0, 15.0))
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 43))
        self.assertEqual(attendance.attendance_time_off_ids, morning | afternoon)
        self.assertEqual(attendance.attendance_time_off, morning)
        self.assertEqual(attendance.minutes_late, 0)

    def test_create_ignores_other_days_and_unvalidated(self):
        self._approve(self._leave(self.employee, self.leave_type, 8.5, 8.75, day=MONDAY + timedelta(days=1)))
        self._leave(self.employee, self.leave_type, 8.5, 8.75)  # confirm only
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 43))
        self.assertFalse(attendance.attendance_time_off)
        self.assertFalse(attendance.attendance_time_off_ids)

    def test_leave_created_validated_links(self):
        """leave_fast_create (splits, copies, imports) creates leaves directly in validate: no approval call."""
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 43))
        leave = self.env['hr.leave'].with_context(leave_fast_create=True, leave_skip_state_check=True).create({
            'name': 'Created validated',
            'employee_id': self.employee.id,
            'work_entry_type_id': self.leave_type.id,
            'request_date_from': MONDAY,
            'request_date_to': MONDAY,
            'request_hour_from': 8.5,
            'request_hour_to': 8.75,
            'state': 'validate',
        })
        self._assert_linked(attendance, leave)
        self.assertEqual(attendance.minutes_late, 0)

    def test_leave_validated_by_write_links(self):
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 43))
        leave = self._leave(self.employee, self.leave_type, 8.5, 8.75)
        leave.sudo().write({'state': 'validate'})
        self._assert_linked(attendance, leave)

    def test_auto_validated_leave_links(self):
        no_validation = self._make_leave_type(code='BHSHATAUTO', validation='no_validation')
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 43))
        leave = self.env['hr.leave'].create({
            'name': 'Auto approved',
            'employee_id': self.employee.id,
            'work_entry_type_id': no_validation.id,
            'request_date_from': MONDAY,
            'request_date_to': MONDAY,
            'request_hour_from': 8.5,
            'request_hour_to': 8.75,
        })
        self.assertEqual(leave.state, 'validate')
        self._assert_linked(attendance, leave)

    def test_approval_links_local_days_only(self):
        """UTC-10: a Monday afternoon leave ends on Tuesday in UTC; Tuesday's attendance is not linked."""
        honolulu = 'Pacific/Honolulu'
        calendar = self._make_calendar('BHS Honolulu')
        user = new_test_user(self.env, login='hat_hnl', email='hat_hnl@example.com', tz=honolulu,
                             groups='base.group_user')
        employee = self.env['hr.employee'].create({
            'name': 'hat_hnl', 'user_id': user.id, 'resource_calendar_id': calendar.id, 'tz': honolulu})
        monday = self._attendance(employee, datetime(2025, 9, 1, 23, 0), datetime(2025, 9, 2, 0, 0))  # 13:00 local
        tuesday = self._attendance(employee, datetime(2025, 9, 2, 19, 0), datetime(2025, 9, 2, 20, 0))  # 09:00 local
        leave = self._leave(employee, self.leave_type, 14.0, 18.0)
        self.assertEqual(leave.date_to.date(), MONDAY + timedelta(days=1))
        self._approve(leave)
        self.assertIn(monday, leave.attendance_ids)
        self.assertNotIn(tuesday, leave.attendance_ids)
        self.assertFalse(tuesday.attendance_time_off)
