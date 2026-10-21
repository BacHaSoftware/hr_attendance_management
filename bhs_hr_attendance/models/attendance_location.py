# -*- coding: utf-8 -*-

import re

from odoo import models, fields, tools, api

# Only Company, Home and Other ship an image: any other location shows the image of Other
IMAGE_PATH = 'bhs_hr_attendance/static/description/%s.png'
DEFAULT_IMAGE_CODE = 'Other'
SAFE_CODE = re.compile(r'^[\w-]+$')


class HrAttendanceLocation(models.Model):
    _name = 'hr.attendance.location'
    _description = 'Attendance Location'

    sequence = fields.Integer("Sequence")
    code = fields.Char('Code', required=True)
    name = fields.Char('Name', required=True, translate=True)
    loc_class_name = fields.Char('Class Name')
    main_location = fields.Boolean('Main location')
    image_url = fields.Char('Image URL', compute='_compute_image_url')

    @api.depends('code')
    def _compute_image_url(self):
        for location in self:
            code = location.code if location._has_image(location.code) else DEFAULT_IMAGE_CODE
            location.image_url = '/' + IMAGE_PATH % code

    @staticmethod
    def _has_image(code):
        if not code or not SAFE_CODE.match(code):
            return False
        try:
            tools.file_path(IMAGE_PATH % code, filter_ext=('.png',))
        except (FileNotFoundError, ValueError):
            return False
        return True
