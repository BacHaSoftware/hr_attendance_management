# -*- coding: utf-8 -*-
"""Systray image of an attendance location.

Only Company, Home and Other ship an image in static/description: any other location uses the image of Other,
so the systray never requests a missing <code>.png (404).
"""
from odoo.tests import TransactionCase, tagged
from odoo.tools import file_open

from .common import MODULE

IMAGE_URL = f'/{MODULE}/static/description/%s.png'
SYSTRAY_TEMPLATE = f'{MODULE}/static/src/components/attendance_menu/attendance_menu.xml'
SYSTRAY_SCRIPT = f'{MODULE}/static/src/components/attendance_menu/attendance_menu.js'


@tagged('post_install', '-at_install')
class TestLocationImage(TransactionCase):

    def _location(self, code):
        return self.env['hr.attendance.location'].create({'code': code, 'name': code})

    def test_default_locations_keep_their_image(self):
        for xmlid, code in (('company', 'Company'), ('home', 'Home'), ('other', 'Other')):
            location = self.env.ref(f'{MODULE}.bhs_attendance_location_{xmlid}')
            self.assertEqual(location.image_url, IMAGE_URL % code)

    def test_location_without_image_uses_other_image(self):
        self.assertEqual(self._location('EE2V1Cafe').image_url, IMAGE_URL % 'Other')

    def test_code_with_path_characters_uses_other_image(self):
        for code in ('../description/Company', 'imgs/x', 'Company.png', 'Cafe Shop'):
            self.assertEqual(self._location(code).image_url, IMAGE_URL % 'Other', code)

    def test_image_follows_a_code_change(self):
        location = self._location('EE2V1Cafe')
        location.code = 'Home'
        self.assertEqual(location.image_url, IMAGE_URL % 'Home')

    def test_systray_uses_the_location_image_url(self):
        with file_open(SYSTRAY_TEMPLATE) as template:
            content = template.read()
        self.assertNotIn('{{loc.code}}.png', content)
        self.assertIn('t-att-src="loc.image_url"', content)
        with file_open(SYSTRAY_SCRIPT) as script:
            self.assertIn("'image_url'", script.read())
