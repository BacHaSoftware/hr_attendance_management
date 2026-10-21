# -*- coding: utf-8 -*-
"""Late minutes (Odoo 20 time off model: hr.work.entry.type).

Schedule 08:30-12:00 / 13:15-18:00 local time (UTC+7), Monday 2025-09-01.
"""
from odoo.tests import TransactionCase, tagged

from .common import MONDAY, SATURDAY, AttendanceCommon, utc


@tagged('post_install', '-at_install')
class TestAttendanceLateTime(AttendanceCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_attendance()
        cls.leave_type = cls._make_leave_type()

    def _validated_leave(self, hour_from, hour_to):
        leave = self._leave(self.employee, self.leave_type, hour_from, hour_to)
        leave.write({'state': 'validate'})
        return leave

    def test_case_1_late_15_minutes(self):
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 45))
        self.assertEqual(attendance.time_check_in, '01:45:00')
        self.assertEqual(attendance.minutes_late, 15)

    def test_case_2_on_time_then_check_in_again(self):
        attendance1 = self._attendance(self.employee, utc(MONDAY, 8, 30), utc(MONDAY, 9, 0))
        self.assertEqual(attendance1.minutes_late, 0)
        attendance2 = self._attendance(self.employee, utc(MONDAY, 9, 10))
        self.assertEqual(attendance2.minutes_late, 0, "second check-in of the half day is never late")

    def test_case_3_late_then_check_in_again(self):
        attendance1 = self._attendance(self.employee, utc(MONDAY, 8, 40), utc(MONDAY, 9, 0))
        self.assertEqual(attendance1.minutes_late, 10)
        attendance2 = self._attendance(self.employee, utc(MONDAY, 9, 10))
        self.assertEqual(attendance2.minutes_late, 0)

    def test_case_4_late_morning_on_time_afternoon(self):
        attendance1 = self._attendance(self.employee, utc(MONDAY, 8, 40), utc(MONDAY, 12, 0))
        self.assertEqual(attendance1.minutes_late, 10)
        attendance2 = self._attendance(self.employee, utc(MONDAY, 13, 10))
        self.assertEqual(attendance2.minutes_late, 0)

    def test_case_5_late_morning_late_afternoon(self):
        attendance1 = self._attendance(self.employee, utc(MONDAY, 8, 40), utc(MONDAY, 12, 0))
        self.assertEqual(attendance1.minutes_late, 10)
        attendance2 = self._attendance(self.employee, utc(MONDAY, 13, 20))
        self.assertEqual(attendance2.minutes_late, 5)

    def test_case_6_second_afternoon_check_in(self):
        attendance1 = self._attendance(self.employee, utc(MONDAY, 8, 40), utc(MONDAY, 12, 0))
        self.assertEqual(attendance1.minutes_late, 10)
        attendance2 = self._attendance(self.employee, utc(MONDAY, 13, 20), utc(MONDAY, 13, 50))
        self.assertEqual(attendance2.minutes_late, 5)
        attendance3 = self._attendance(self.employee, utc(MONDAY, 13, 55))
        self.assertEqual(attendance3.minutes_late, 0)

    def test_case_7_late_arrival_approved_check_in_inside(self):
        self._validated_leave(8.5, 8.75)
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 43))
        self.assertTrue(attendance.attendance_time_off)
        self.assertEqual(attendance.minutes_late, 0)

    def test_case_8_late_arrival_approved_check_in_after(self):
        self._validated_leave(8.5, 8.75)
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 47))
        self.assertEqual(attendance.minutes_late, 2)

    def test_case_9_morning_check_in_afternoon_time_off(self):
        self._validated_leave(13.25, 13.5)
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 43))
        self.assertEqual(attendance.minutes_late, 13)

    def test_case_10_only_afternoon_on_time(self):
        attendance = self._attendance(self.employee, utc(MONDAY, 13, 10))
        self.assertEqual(attendance.minutes_late, 0)

    def test_case_11_only_afternoon_late(self):
        attendance = self._attendance(self.employee, utc(MONDAY, 13, 19))
        self.assertEqual(attendance.minutes_late, 4)

    def test_case_12_time_off_morning_and_afternoon(self):
        self._validated_leave(8.5, 8.75)
        self._validated_leave(13.25, 13.5)
        attendance1 = self._attendance(self.employee, utc(MONDAY, 8, 40), utc(MONDAY, 11, 0))
        self.assertEqual(len(attendance1.attendance_time_off_ids), 2)
        self.assertEqual(attendance1.minutes_late, 0)
        attendance2 = self._attendance(self.employee, utc(MONDAY, 13, 34))
        self.assertEqual(attendance2.minutes_late, 4)

    def test_case_13_two_time_off_in_the_morning(self):
        self._validated_leave(8.5, 8.75)
        self._validated_leave(11, 12)
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 50))
        self.assertEqual(attendance.minutes_late, 5)

    def test_weekend_not_late(self):
        attendance = self._attendance(self.employee, utc(SATURDAY, 9, 30), utc(SATURDAY, 11, 0))
        self.assertEqual(attendance.minutes_late, 0)

    def test_unvalidated_time_off_ignored(self):
        self._leave(self.employee, self.leave_type, 8.5, 8.75)
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 43))
        self.assertFalse(attendance.attendance_time_off)
        self.assertEqual(attendance.minutes_late, 13)

    def test_late_recomputed_when_check_in_changes(self):
        attendance = self._attendance(self.employee, utc(MONDAY, 8, 45), utc(MONDAY, 12, 0))
        attendance.check_in = utc(MONDAY, 9, 0)
        self.assertEqual(attendance.minutes_late, 30)

    def test_generated_time_rule_records_not_late(self):
        """Odoo 20 time rules split attendances into generated records (source_attendance_id / time_rule_id):
        their check-in is not an employee check-in."""
        source = self._attendance(self.employee, utc(MONDAY, 8, 20), utc(MONDAY, 12, 0))
        remainder = self._attendance(self.employee, utc(MONDAY, 13, 40), utc(MONDAY, 17, 30),
                                     source_attendance_id=source.id)
        self.assertEqual(remainder.minutes_late, 0)
        overtime_type = self.env['hr.work.entry.type'].create({'name': 'BHS HAT overtime', 'code': 'BHSHATOT'})
        rule = self.env['hr.time.rule'].create({
            'name': 'BHS HAT overtime rule', 'work_entry_type_id': overtime_type.id, 'active': False})
        output = self._attendance(self.employee_1730, utc(MONDAY, 9, 0), utc(MONDAY, 12, 0),
                                  time_rule_id=rule.id, work_entry_type_id=overtime_type.id)
        self.assertEqual(output.minutes_late, 0)
        late = self.env['hr.attendance'].search([('minutes_late', '>', 0)])
        self.assertNotIn(remainder, late)
        self.assertNotIn(output, late)
