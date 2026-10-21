from odoo import models, fields

class HrWorkLocation(models.Model):
    _inherit = 'hr.work.location'

    radius = fields.Float(string='Radius', default=0.0)
