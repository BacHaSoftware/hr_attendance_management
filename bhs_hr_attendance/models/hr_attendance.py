# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from odoo.exceptions import AccessError, UserError, ValidationError
import operator
import logging
_logger = logging.getLogger(__name__)

time_format = "%H:%M:%S"
# Half a minute, in hours
WORKING_TIME_TOLERANCE = 0.5 / 60


def utc_dt(dt, tz=None):
    """Convert the naive local datetime ``dt`` of time zone ``tz`` to a naive UTC datetime."""
    return dt.replace(tzinfo=ZoneInfo(tz or 'UTC')).astimezone(timezone.utc).replace(tzinfo=None)


class BHHrLeave(models.Model):
    _inherit = 'hr.leave'

    # The description stays required on the forms (views/hr_leave_view.xml); the field keeps its core definition.
    attendance_ids = fields.Many2many(
        'hr.attendance',
        'hr_leave_attendance_rel',
        'leave_id',
        'attendance_id',
        string="Related Attendances"
    )

    def action_approve(self, check_state=True):
        for leave in self:
            if not (check_state and leave.can_validate or not check_state and leave.validation_type != "both"
                    or check_state and leave.can_approve or not check_state and leave.validation_type == 'both'):
                raise UserError(self.env._('You cannot approve this leave.'))

        result = super().action_approve(check_state)

        # The attendances are linked by write() when the core approval sets the state to validate
        for leave in self:
            if leave.state == 'validate':
                leave._bhs_notify_approved()
        return result

    @api.model_create_multi
    def create(self, vals_list):
        leaves = super().create(vals_list)
        # leave_fast_create (splits, copies, time rules, imports) creates leaves directly in validate
        leaves.filtered(lambda leave: leave.state == 'validate')._bhs_link_attendances()
        return leaves

    def write(self, vals):
        result = super().write(vals)
        # Every approval path (action_approve, auto approval, _action_validate, RPC) ends with this write
        if vals.get('state') == 'validate':
            self._bhs_link_attendances()
        return result

    def _bhs_local_days(self):
        """First and last local day of the leave (employee time zone)."""
        self.ensure_one()
        if self.request_date_from:
            return self.request_date_from, self.request_date_to or self.request_date_from
        tz = ZoneInfo(self.tz or 'UTC')
        first_day, last_day = (
            dt.replace(tzinfo=timezone.utc).astimezone(tz).date() for dt in (self.date_from, self.date_to))
        return first_day, last_day

    def _bhs_link_attendances(self):
        """Link the attendances checked in on the local days of the validated leaves."""
        Attendance = self.env['hr.attendance'].sudo()
        for leave in self:
            if leave.state != 'validate' or not leave.employee_id or not leave.date_from:
                continue
            # Time zone of the request dates (core: employee version tz, then user partner, company)
            tz = leave.tz
            first_day, last_day = leave._bhs_local_days()
            day_start = datetime.combine(first_day, datetime.min.time())
            next_day = datetime.combine(last_day, datetime.min.time()) + timedelta(days=1)
            attendances = Attendance.search([
                ('employee_id', '=', leave.employee_id.id),
                ('check_in', '>=', utc_dt(day_start, tz)),
                ('check_in', '<', utc_dt(next_day, tz)),
            ])
            # Written on the attendance side (same relation table): no recursion into this write()
            attendances.write({
                'attendance_time_off': leave.id,
                'attendance_time_off_ids': [fields.Command.link(leave.id)],
            })

    def _bhs_notify_approved(self):
        """Notify the followers that the time off has been approved."""
        self.ensure_one()
        email_from = self.env.user.email_formatted
        subject = _("Time off: %(request_name)s has been approved.", request_name=self.display_name)
        message = self.env['mail.message'].sudo().create({
            'subject': subject,
            'body': subject,
            'record_name': self.display_name,
            'author_id': self.env.user.partner_id.id,
            'email_from': email_from,
            'reply_to': email_from,
            'model': self._name,
            'res_id': self.id,
            'reply_to_force_new': True,
            'email_add_signature': True,
            'partner_ids': [fields.Command.set(self.message_follower_ids.partner_id.ids)],
        })
        self._notify_thread(message)


class BHHrAttendance(models.Model):
    _inherit = 'hr.attendance'

    attendance_location = fields.Many2one(
        'hr.attendance.location', 'Check in location',
        default=lambda self: self.env.ref('bhs_hr_attendance.bhs_attendance_location_company', raise_if_not_found=False)
    )
    minutes_late = fields.Integer(string="Minutes Late ", compute='_compute_minutes_late',
                                  search='_search_late_employee', readonly=True, store=True)
    time_check_in = fields.Char(string="Time Check In", compute='_compute_check_in', store=True)
    attendance_time_off = fields.Many2one('hr.leave', store=True)
    # Several time off records on the same day
    attendance_time_off_ids = fields.Many2many(
        'hr.leave',
        'hr_leave_attendance_rel',
        'attendance_id',
        'leave_id',
        string="Related Leaves"
    )

    in_device = fields.Char(string="Check In Device")
    out_device = fields.Char(string="Check Out Device")

    # Odoo 20: core removed this field, the module defines it
    overtime_hours = fields.Float(string="Over Time", tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        today = fields.Datetime.now().date()
        for vals in vals_list:
            if vals.get('check_in') and isinstance(vals.get('check_in'), str):
                if datetime.strptime(vals['check_in'], '%Y-%m-%d %H:%M:%S').date() > today:
                    raise ValidationError(_('Check-in can not later than today (%s)', today))

        res = super().create(vals_list)

        for attendance in res:
            # Validated leaves covering the local check-in day (multi-day leaves, check-ins before 07:00 in UTC+7)
            tz = ZoneInfo(attendance.employee_id._get_tz(attendance.check_in))
            local_day = attendance.check_in.replace(tzinfo=timezone.utc).astimezone(tz).date()
            leaves = self.env['hr.leave'].sudo().search([
                ('employee_id', '=', attendance.employee_id.id),
                ('state', '=', 'validate'),
                ('request_date_from', '<=', local_day),
                ('request_date_to', '>=', local_day),
            ], order='date_from, id')
            if leaves:
                attendance.write({
                    'attendance_time_off': leaves[0].id,
                    'attendance_time_off_ids': [fields.Command.set(leaves.ids)],
                })
        return res

    def write(self, vals):
        today = fields.Datetime.now().date()
        if vals.get('check_in') and isinstance(vals.get('check_in'), str):
            if datetime.strptime(vals['check_in'], '%Y-%m-%d %H:%M:%S').date() > today:
                raise ValidationError(_('Check-in can not later than today (%s)', today))

        return super().write(vals)

    def _string_hour_to_utc_datetime(self, string_hour, check_in_time):
        time_part = datetime.strptime(string_hour, time_format)
        return check_in_time.replace(
            hour=time_part.hour,
            minute=time_part.minute,
            second=time_part.second,
            microsecond=0
        )

    def _get_old_attendance(self, string_utc_hour_start, string_utc_hour_end, employee_id, check_in_time):
        """Attendances of the employee already checked out in the same half day (before ``check_in_time``)."""
        time_utc_attendance_start = self._string_hour_to_utc_datetime(string_utc_hour_start, check_in_time)
        time_utc_attendance_end = self._string_hour_to_utc_datetime(string_utc_hour_end, check_in_time)
        return self.env['hr.attendance'].sudo().search([
            ('employee_id', '=', employee_id),
            ('check_out', '>=', time_utc_attendance_start),
            ('check_out', '<=', time_utc_attendance_end),
            ('check_out', '<=', check_in_time)
        ])

    def _check_attendance_timeoff(self, string_utc_hour_start, string_utc_hour_end, attendance):
        """Validated time off overlapping the half day: (found, start, end) of the earliest one (UTC strings)."""
        time_utc_attendance_start = self._string_hour_to_utc_datetime(string_utc_hour_start, attendance.check_in)
        time_utc_attendance_end = self._string_hour_to_utc_datetime(string_utc_hour_end, attendance.check_in)
        check_time_off = attendance.attendance_time_off_ids.filtered(
            lambda x: x.date_from <= time_utc_attendance_end and x.date_to >= time_utc_attendance_start and x.state == 'validate'
        )
        if not check_time_off:
            return False, '', ''
        check_time_off = check_time_off.sorted(key=lambda r: r.date_from)
        return True, check_time_off[0].date_from.strftime(time_format), check_time_off[0].date_to.strftime(time_format)

    def _calculate_minutes_late(self, utc_attendance_start, utc_attendance_end, check_in_str, check_in_time,
                                hour_from, hour_to, check_time_off, employee_id):
        minutes_late = 0
        check_attendance = self._get_old_attendance(utc_attendance_start, utc_attendance_end, employee_id, check_in_time)
        if check_attendance:
            return minutes_late
        # Late arrival approved at the start of the half day
        if check_time_off and hour_from <= utc_attendance_start and hour_to < check_in_str < utc_attendance_end:
            check_in = self._string_hour_to_utc_datetime(check_in_str, check_in_time)
            hour_to = self._string_hour_to_utc_datetime(hour_to, check_in_time)
            minutes_late = (check_in - hour_to).total_seconds() // 60
            return minutes_late
        # Time off in the middle of the half day, or no time off
        elif (check_time_off and hour_from > utc_attendance_start) or not check_time_off:
            check_in = self._string_hour_to_utc_datetime(check_in_str, check_in_time)
            attendance_start = self._string_hour_to_utc_datetime(utc_attendance_start, check_in_time)
            minutes_late = (check_in - attendance_start).total_seconds() // 60
            return minutes_late

    @api.depends('check_in', 'attendance_time_off.state', 'attendance_time_off',
                 'source_attendance_id', 'time_rule_id')
    def _compute_minutes_late(self):
        for attendance in self:
            tz = attendance.employee_id.tz
            attendance.minutes_late = 0
            # Odoo 20 time rules split attendances into generated records (overtime, remainders):
            # their check-in is not an employee check-in, so they are never late.
            if attendance.source_attendance_id or attendance.time_rule_id:
                continue

            working_days = []
            for att in attendance.employee_id.resource_calendar_id.attendance_ids:
                if att.dayofweek not in working_days:
                    working_days.append(att.dayofweek)

            # Convert float to datetime
            attendance_start_time_str = str(timedelta(hours=attendance.employee_id.working_hour_from))
            attendance_start_time = datetime.strptime(attendance_start_time_str, time_format).replace(
                year=datetime.today().year)

            attendance_end_time_str = str(timedelta(hours=attendance.employee_id.working_hour_to))
            attendance_end_time = datetime.strptime(attendance_end_time_str, time_format).replace(
                year=datetime.today().year)

            attendance_break_time_str = str(timedelta(hours=attendance.employee_id.break_from))
            attendance_break_time = datetime.strptime(attendance_break_time_str, time_format).replace(
                year=datetime.today().year)

            afternoon_start_time_str = str(timedelta(hours=attendance.employee_id.break_to))
            afternoon_start_time = datetime.strptime(afternoon_start_time_str, time_format).replace(
                year=datetime.today().year)

            # Convert to string - only time, utc
            utc_attendance_start = utc_dt(attendance_start_time, tz).strftime(time_format)
            utc_attendance_break = utc_dt(attendance_break_time, tz).strftime(time_format)
            utc_afternoon_start = utc_dt(afternoon_start_time, tz).strftime(time_format)
            utc_attendance_end = utc_dt(attendance_end_time, tz).strftime(time_format)

            check_in = attendance.time_check_in
            check_time_off_morning = False
            check_time_off_afternoon = False
            hour_from_morning = ''
            hour_to_morning = ''
            hour_from_afternoon = ''
            hour_to_afternoon = ''
            if attendance.attendance_time_off:
                check_time_off_morning, hour_from_morning, hour_to_morning = self._check_attendance_timeoff(
                    utc_attendance_start, utc_attendance_break, attendance)
                check_time_off_afternoon, hour_from_afternoon, hour_to_afternoon = self._check_attendance_timeoff(
                    utc_afternoon_start, utc_attendance_end, attendance)

            """
            No late minutes for make-up work outside working hours (before the start, after the end, weekends)
            and for the second check-in of a half day.
            With approved time off:
            - Case 1: absence from the start of the morning, ending before the lunch break
                --> minutes late = check_in - timeoff.date_to
            - Case 2: absence in the middle of the morning (policy 8:00, absence 10:00-11:00)
                --> minutes late = check_in - working_hour_from
            - Case 3: morning off or absence in the middle of the afternoon, late afternoon check-in
                --> minutes late = check_in - afternoon start
            - Case 4: absence at the start of the afternoon
                --> minutes late = check_in - timeoff.date_to
            """

            if str(attendance.check_in.weekday()) not in working_days:  # weekend check-in
                pass
            elif utc_attendance_start < check_in < utc_attendance_break:  # morning check-in
                attendance.minutes_late = self._calculate_minutes_late(utc_attendance_start,
                                                                       utc_attendance_break,
                                                                       check_in,
                                                                       attendance.check_in,
                                                                       hour_from_morning,
                                                                       hour_to_morning,
                                                                       check_time_off_morning,
                                                                       attendance.employee_id.id)

            elif utc_afternoon_start < check_in < utc_attendance_end:  # afternoon check-in
                attendance.minutes_late = self._calculate_minutes_late(utc_afternoon_start,
                                                                       utc_attendance_end,
                                                                       check_in,
                                                                       attendance.check_in,
                                                                       hour_from_afternoon,
                                                                       hour_to_afternoon,
                                                                       check_time_off_afternoon,
                                                                       attendance.employee_id.id)

    @api.depends('check_in')
    def _compute_check_in(self):
        for attendance in self:
            attendance.time_check_in = attendance.check_in.time()

    def _search_late_employee(self, opt, value):
        attendances = self.env['hr.attendance'].sudo().search([])

        if opt == '!=' and value == False and type(value) == bool:
            return [('id', 'in', attendances.ids)]

        if opt == '=' and value == False and type(value) == bool:
            return [('id', 'in', False)]

        def cmp(arg1, op, arg2):
            ops = {
                '<': operator.lt,
                '<=': operator.le,
                '=': operator.eq,
                '!=': operator.ne,
                '>=': operator.ge,
                '>': operator.gt,
                'in': lambda a, b: a in b if b else False,
                'not in': lambda a, b: a not in b if b else True,
            }
            op_func = ops.get(op)
            if op_func:
                return op_func(arg1, arg2)
            _logger.warning("[cmp] unsupported operator: %s", op)
            return False

        res = []

        for rec in attendances:
            if cmp(rec.minutes_late, opt, value):
                res.append(int(rec.id))

        return [('id', 'in', res)]

    def _bhs_check_cron_access(self):
        # Public methods (RPC) writing every open attendance with sudo(): cron (OdooBot) or administrators only
        if not (self.env.is_system() or self.env.user._is_superuser()):
            raise AccessError(_("Only the scheduled actions can check out the open attendances."))

    def _bhs_auto_checkout(self, attendances):
        """Close each attendance in its own savepoint: a record that cannot be closed (e.g. a check-in after now)
        is logged and skipped, the others are still closed."""
        now = fields.Datetime.now()
        for attendance in attendances:
            try:
                with self.env.cr.savepoint():
                    attendance.write({'check_out': now})
            except Exception:
                _logger.exception("Auto checkout of attendance %s (employee %s) failed",
                                  attendance.id, attendance.employee_id.id)

    @api.model
    def auto_checkout(self):
        self._bhs_check_cron_access()
        self._bhs_auto_checkout(self.sudo().search([('check_out', '=', None)]))

    @api.model
    def auto_checkout_by_working_time(self, time):
        self._bhs_check_cron_access()
        # Working hours are floats (17:30 = 17.5): compare within half a minute, not with ==
        self._bhs_auto_checkout(self.sudo().search([('check_out', '=', None)]).filtered(
            lambda r: abs(r.employee_id.working_hour_to - time) < WORKING_TIME_TOLERANCE
        ))


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    whitelist_ip = fields.Char(string="Whitelist IP")
    list_dynamic_ip = fields.Char(string="List Dynamic IP")

    @api.model
    def get_values(self):
        res = super().get_values()
        # False, not []: a list in a Char field is shown as the text "[]"
        whitelist_ip = self.env['ir.config_parameter'].sudo().get_str('whitelist_ip') or False
        list_dynamic_ip = self.env['ir.config_parameter'].sudo().get_str('list_dynamic_ip') or False
        res.update({
            'whitelist_ip': whitelist_ip,
            'list_dynamic_ip': list_dynamic_ip
        })
        return res

    def set_values(self):
        super().set_values()
        # None removes the value; False would be stored as the string "False"
        self.env['ir.config_parameter'].sudo().set_str("whitelist_ip", self.whitelist_ip or None)
        self.env['ir.config_parameter'].sudo().set_str("list_dynamic_ip", self.list_dynamic_ip or None)
