# -*- coding: utf-8 -*-
"""bhs_dynamic_attendance_tracker ships the same model (hr.attendance.location), fields, settings keys and systray:
Odoo must refuse to install it next to this module, and with it bhs_hr_shift_assignment (depends on it)."""
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

TWIN = 'bhs_dynamic_attendance_tracker'


@tagged('post_install', '-at_install')
class TestExcludes(TransactionCase):

    def test_manifest_excludes_the_twin_module(self):
        module = self.env['ir.module.module'].search([('name', '=', 'bhs_hr_attendance')])
        self.assertIn(TWIN, module.exclusion_ids.mapped('name'))

    def _assert_install_refused(self, name):
        module = self.env['ir.module.module'].search([('name', '=', name)])
        if not module or module.state != 'uninstalled':
            self.skipTest(f"{name} is not available as an uninstalled module in this database")
        with self.assertRaisesRegex(UserError, 'incompatible'):
            module.button_install()
        self.assertEqual(module.state, 'uninstalled')

    def test_installing_the_twin_module_is_refused(self):
        self._assert_install_refused(TWIN)

    def test_installing_a_module_depending_on_the_twin_is_refused(self):
        self._assert_install_refused('bhs_hr_shift_assignment')
