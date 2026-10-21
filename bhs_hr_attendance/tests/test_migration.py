# -*- coding: utf-8 -*-
"""20.0.1.0.4 post-migrate: attendances saved without a location (default pointing at a missing xmlid) get
the module's Company location; filled locations, leave links and stored minutes_late are left alone."""
import importlib.util

from odoo.tests import TransactionCase, tagged
from odoo.tools.misc import file_path

from .common import MODULE, MONDAY, AttendanceCommon, utc


@tagged('post_install', '-at_install')
class TestEmptyLocationMigration(AttendanceCommon, TransactionCase):

    SCRIPT_NAME = f'odoo.addons.{MODULE}.migrations.post_migrate_20_0_1_0_4'
    DONE_LOG = 'Set the Company location on %s attendances without a location'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_attendance()

    def _load_script(self):
        path = file_path(f'{MODULE}/migrations/20.0.1.0.4/post-migrate.py')
        spec = importlib.util.spec_from_file_location(self.SCRIPT_NAME, path)
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        return script

    def _seed(self, empty=True):
        """Attendance A (location emptied in SQL when ``empty``) and B at Home."""
        self.env.flush_all()
        # legacy empty rows of the database copy must not change the count logged by the script
        self.env.cr.execute("UPDATE hr_attendance SET attendance_location = %s WHERE attendance_location IS NULL",
                            (self.loc_other.id,))
        att_a = self._attendance(self.employee, utc(MONDAY, 8, 30), utc(MONDAY, 12, 0))
        att_b = self._attendance(self.employee_1730, utc(MONDAY, 8, 30), utc(MONDAY, 12, 0),
                                 attendance_location=self.loc_home.id)
        self.env.flush_all()
        if empty:
            self.env.cr.execute("UPDATE hr_attendance SET attendance_location = NULL WHERE id = %s", (att_a.id,))
        self.env.invalidate_all()
        return att_a, att_b

    def _write_dates(self, attendances):
        self.env.cr.execute("SELECT id, write_date FROM hr_attendance WHERE id IN %s", (tuple(attendances.ids),))
        return dict(self.env.cr.fetchall())

    def _messages(self, logs):
        return [record.getMessage() for record in logs.records]

    def test_upgrade_sets_company_on_empty_location(self):
        att_a, att_b = self._seed()
        self.assertFalse(att_a.attendance_location)
        minutes_late = (att_a.minutes_late, att_b.minutes_late)
        write_dates = self._write_dates(att_a | att_b)
        with self.assertLogs(self.SCRIPT_NAME, level='INFO') as logs:
            self._load_script().migrate(self.env.cr, '20.0.1.0.3')
        self.env.invalidate_all()
        self.assertEqual(att_a.attendance_location, self.loc_company)
        self.assertEqual(att_b.attendance_location, self.loc_home)
        self.assertEqual((att_a.minutes_late, att_b.minutes_late), minutes_late)
        self.assertEqual(self._write_dates(att_a | att_b), write_dates, "Raw SQL: write_date untouched")
        self.assertIn(self.DONE_LOG % 1, self._messages(logs))

    def test_upgrade_without_empty_rows_changes_nothing(self):
        att_a, att_b = self._seed(empty=False)
        with self.assertLogs(self.SCRIPT_NAME, level='INFO') as logs:
            self._load_script().migrate(self.env.cr, '20.0.1.0.3')
        self.env.invalidate_all()
        self.assertEqual(att_a.attendance_location, self.loc_company)
        self.assertEqual(att_b.attendance_location, self.loc_home)
        self.assertIn(self.DONE_LOG % 0, self._messages(logs))

    def test_fresh_install_does_nothing(self):
        att_a, att_b = self._seed()
        self._load_script().migrate(self.env.cr, None)
        self.env.invalidate_all()
        self.assertFalse(att_a.attendance_location)
        self.assertEqual(att_b.attendance_location, self.loc_home)

    def _assert_no_change_with_warning(self):
        att_a, att_b = self._seed()
        with self.assertLogs(self.SCRIPT_NAME, level='INFO') as logs:
            self._load_script().migrate(self.env.cr, '20.0.1.0.3')
        self.env.invalidate_all()
        self.assertFalse(att_a.attendance_location)
        self.assertEqual(att_b.attendance_location, self.loc_home)
        self.assertTrue([record for record in logs.records if record.levelname == 'WARNING'])
        self.assertNotIn(self.DONE_LOG % 1, self._messages(logs))

    def test_missing_company_xmlid_changes_nothing(self):
        self.env.cr.execute("DELETE FROM ir_model_data WHERE module = %s AND name = %s",
                            (MODULE, 'bhs_attendance_location_company'))
        self._assert_no_change_with_warning()

    def test_deleted_company_record_changes_nothing(self):
        # the xmlid points at a location id that no longer exists
        self.env.cr.execute("""
            UPDATE ir_model_data
               SET res_id = (SELECT COALESCE(MAX(id), 0) + 1000 FROM hr_attendance_location)
             WHERE module = %s AND name = %s
        """, (MODULE, 'bhs_attendance_location_company'))
        self._assert_no_change_with_warning()
