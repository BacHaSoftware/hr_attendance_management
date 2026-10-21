# -*- coding: utf-8 -*-

import ipaddress
import logging
import re

from odoo import _, fields, models, exceptions
from odoo.http import request
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

# Separators of the IP settings, also for the legacy Python list text ("['117.6.134.241', ...]")
IP_SEPARATORS = re.compile(r"[\s,;\[\]'\"()]+")
# Last octet of a dynamic IP entry written as a placeholder ('117.6.134.xxx')
WILDCARD_OCTETS = ('x', 'xx', 'xxx', '*')


class HrEmployeeBase(models.Model):
    _inherit = "hr.employee"

    is_attending = fields.Boolean('Attending', compute='_compute_attend_status', search='_search_attending_employee')
    working_hour_from = fields.Float(string='Work from', required=True, index=True, related='resource_calendar_id.hour_from',
                             help="Start and End time of working.\n"
                                  "A specific value of 24:00 is interpreted as 23:59:59.999999.")
    working_hour_to = fields.Float(string='Work to', related='resource_calendar_id.hour_to', required=True)
    break_from = fields.Float(string='Morning End Time', related='resource_calendar_id.break_from', required=True)
    break_to = fields.Float(string='Afternoon Start Time', related='resource_calendar_id.break_to', required=True)
    # Odoo 20 reads hr.employee as the user: a stored field without groups breaks the self check-in of employees
    is_late = fields.Boolean(string='Is late', default=False, groups='hr.group_hr_user')

    def _compute_attend_status(self):
        attendances = self.env['hr.attendance'].search([('check_out', '=', False)])
        for rec in self:
            rec.is_attending = attendances.filtered(lambda a: a.employee_id == rec)

    def _search_attending_employee(self, operator, value):
        # 20 normalises boolean domains before calling the search method: '= True' arrives as "in [True]"
        if operator in ('=', '!='):
            value = [value]
            operator = 'in' if operator == '=' else 'not in'
        if operator not in ('in', 'not in'):
            return NotImplemented
        attending = True in value
        if operator == 'not in':
            attending = not attending
        attendances = self.env['hr.attendance'].search([('check_out', '=', False)])
        return [('id', 'in' if attending else 'not in', attendances.employee_id.ids)]

    def _bhs_ip_networks(self, setting, dynamic=False):
        """Networks of an IP setting. Whitelist entries: IPv4/IPv6 address or CIDR. Dynamic entries: the /24 of
        an IPv4 prefix ('117.6.134', '117.6.134.xxx' or an address of the network) or a CIDR."""
        networks = []
        for entry in IP_SEPARATORS.split(setting or ''):
            if not entry:
                continue
            candidate = entry
            if dynamic and '/' not in entry and ':' not in entry:
                octets = entry.split('.')
                if len(octets) == 4 and octets[3].lower() in WILDCARD_OCTETS:
                    octets = octets[:3]
                if len(octets) in (3, 4):
                    candidate = '.'.join(octets[:3] + ['0']) + '/24'
            try:
                networks.append(ipaddress.ip_network(candidate, strict=False))
            except ValueError:
                _logger.warning("Ignored invalid IP entry %r of the attendance IP settings", entry)
        return networks

    def _bhs_ip_allowed(self, remote_ip):
        """Exact match of the client IP with one entry of the whitelist or of the dynamic IP list."""
        try:
            address = ipaddress.ip_address(remote_ip)
        except ValueError:
            return False
        params = self.env['ir.config_parameter'].sudo()
        networks = (self._bhs_ip_networks(params.get_str('whitelist_ip'))
                    + self._bhs_ip_networks(params.get_str('list_dynamic_ip'), dynamic=True))
        return any(address in network for network in networks)

    def _bhs_attendance_action_change(self, geo_information=None):
        """Check in (new attendance) or check out (close the open attendance)."""
        self.ensure_one()
        action_date = fields.Datetime.now()

        if self.attendance_state != 'checked_in':
            if geo_information:

                location_id = geo_information.get('location_id')
                comp_location = self.env['hr.attendance.location']
                if isinstance(location_id, int) and not isinstance(location_id, bool) and location_id > 0:
                    comp_location = comp_location.sudo().browse(location_id).exists()
                if not comp_location:
                    raise UserError(_('Location attendance not found!'))

                if comp_location.main_location and self.env.user.restrict_attendance and geo_information['mode'] != 'app':
                    if not self._bhs_ip_allowed(request.httprequest.environ['REMOTE_ADDR']):
                        raise AccessError(_("You are not in the allowed check in area"))

                vals = {
                    'employee_id': self.id,
                    'attendance_location': comp_location.id,
                    'check_in': action_date,
                    **{'in_%s' % key: geo_information[key]
                        for key in geo_information if key not in ["location_id"]}
                }

            else:
                vals = {
                    'employee_id': self.id,
                    'check_in': action_date,
                }

            return self.env['hr.attendance'].create(vals)

        attendance = self.env['hr.attendance'].search([('employee_id', '=', self.id), ('check_out', '=', False)], limit=1)
        if attendance:
            if geo_information:
                attendance.write({
                    'check_out': action_date,
                    **{'out_%s' % key: geo_information[key]
                        for key in geo_information if key not in ["location_id"]}
                })
            else:
                attendance.write({'check_out': action_date})

        else:
            raise exceptions.UserError(_(
                'Cannot perform check out on %(empl_name)s, could not find corresponding check in. '
                'Your attendances have probably been modified manually by human resources.',
                empl_name=self.sudo().name))

        return attendance
