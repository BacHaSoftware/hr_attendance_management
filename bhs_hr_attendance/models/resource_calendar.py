# -*- coding: utf-8 -*-

from odoo import models, fields


class BHResourceCalendar(models.Model):
    _inherit = 'resource.calendar'

    # default 0.0 (= unset): existing calendars get a value on install, so the NOT NULL constraint can be added
    hour_from = fields.Float(string='Work from', required=True, index=True, default=0.0,
                             help="Start and End time of working.\n"
                                  "A specific value of 24:00 is interpreted as 23:59:59.999999.")
    hour_to = fields.Float(string='Work to', required=True, default=0.0)
    break_from = fields.Float(string='Morning End Time', required=True, default=0.0)
    break_to = fields.Float(string='Afternoon Start Time', required=True, default=0.0)
