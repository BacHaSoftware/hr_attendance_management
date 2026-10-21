import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Every attendance with an empty location (mostly rows created while the default location pointed at a
    missing xmlid) gets the module's Company location. Filled locations, leave links and stored minutes_late are
    left alone."""
    if not version:
        return
    cr.execute("""
        SELECT loc.id
          FROM ir_model_data imd
          JOIN hr_attendance_location loc ON loc.id = imd.res_id
         WHERE imd.module = 'bhs_hr_attendance'
           AND imd.name = 'bhs_attendance_location_company'
           AND imd.model = 'hr.attendance.location'
    """)
    row = cr.fetchone()
    if not row:
        _logger.warning("Company attendance location (bhs_hr_attendance.bhs_attendance_location_company) not found: "
                        "attendances without a location are left empty")
        return
    cr.execute("""
        UPDATE hr_attendance
           SET attendance_location = %s
         WHERE attendance_location IS NULL
    """, (row[0],))
    _logger.info("Set the Company location on %s attendances without a location", cr.rowcount)
