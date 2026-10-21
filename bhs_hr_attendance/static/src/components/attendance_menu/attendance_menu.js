/* @odoo-module */

import { Component, proxy } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";
const { DateTime } = luxon;


export class ActivityMenu extends Component {
    static components = {Dropdown, DropdownItem};
    static template = "bhs_hr_attendance.attendance_menu";

    setup() {
        this.rpc = rpc;
        this.orm = useService("orm");
        this.ui = useService("ui");
        this.employee = false;
        // Odoo 20 (OWL 3): everything read by the template lives in the reactive state
        this.state = proxy({
            checkedIn: false,
            isDisplayed: false,
            isFirstAttendance: false,
            isLate: false,
            lateMinutes: 0,
            workingTo: null,
            lastCheckIn: "",
            hoursToday: "",
            hoursPreviouslyToday: "",
            lastAttendanceWorkedHours: "",
            locations: [],
            // a check in / out request is pending
            inFlight: false,
        });
        this.date_formatter = registry.category("formatters").get("float_time")
        this.dropdown = useDropdownState();
        // Odoo 20 no longer binds the callback to the component
        this.onClickSignInOut = useDebounced(this.signInOut.bind(this), 200);
        // load data but do not wait for it to render to prevent from delaying the whole webclient
        this.searchReadEmployee();
        this.searchReadAttendanceLocation();
    }

    async searchReadEmployee(){
        const result = await this.rpc("/bhs_hr_attendance/attendance_user_data");
        this.employee = result;
        if (this.employee.id) {
            this.state.hoursToday = this.date_formatter(
                this.employee.hours_today
            );
            this.state.hoursPreviouslyToday = this.date_formatter(
                this.employee.hours_previously_today
            );
            this.state.lastAttendanceWorkedHours = this.date_formatter(
                this.employee.last_attendance_worked_hours
            );
            this.state.lastCheckIn = deserializeDateTime(this.employee.last_check_in).toLocaleString(DateTime.TIME_SIMPLE);
            this.state.checkedIn = this.employee.attendance_state === "checked_in";
            this.state.isFirstAttendance = this.employee.hours_previously_today === 0;
            this.state.isDisplayed = this.employee.display_systray;

            // Use backend-calculated minutes_late
            this.state.lateMinutes = this.employee.attendance.minutes_late || 0;
            this.state.isLate = this.state.lateMinutes > 0;

            // Compute workingTo time if late
            if (this.state.isLate && this.employee.attendance.check_in) {
                const checkInTime = deserializeDateTime(this.employee.attendance.check_in);
                const workingHourTo = new Date(checkInTime);
                workingHourTo.setHours(Math.floor(this.employee.working_hour_to));
                workingHourTo.setMinutes((this.employee.working_hour_to % 1) * 60);
                workingHourTo.setSeconds(0);
                workingHourTo.setMilliseconds(0);

                const workingTo = new Date(workingHourTo);
                workingTo.setMinutes(workingTo.getMinutes() + this.state.lateMinutes);

                this.state.workingTo = workingTo.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
            } else {
                this.state.workingTo = null;
            }
        }
    }

    async searchReadAttendanceLocation(){
        const locations = await this.orm.searchRead(
            'hr.attendance.location', [],
            ['id', 'code', 'name','loc_class_name','main_location', 'image_url'],
        );
        this.state.locations = locations;
    }

    customNotification(title, message) {
        this.env.services['action'].doAction({
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': title,
                'message': message,
                'type': 'danger',
                'sticky': false,
            }
        });
    }

    async signInOut(loc_id) {
        // A check in / out is already running (double click): ignore the click
        if (this.state.inFlight) {
            return;
        }
        this.state.inFlight = true;
        try {
            const id_location = loc_id ? parseInt(loc_id) : undefined;

            if (!navigator.geolocation) {
                this.customNotification('Error','Geolocation is not supported by this browser.')
                return;
            }

            await new Promise((resolve) => navigator.geolocation.getCurrentPosition(
                async ({coords: {latitude, longitude}}) => {
                    try {
                        await this.rpc(
                            "/bhs_hr_attendance/systray_check_in_out",
                            {latitude, longitude, id_location}
                        )

                        await this.searchReadEmployee();
                        await this.searchReadAttendanceLocation();
                    } finally {
                        resolve();
                    }
                },
                async err => {
                    try {
                        switch(err.code) {
                            case err.PERMISSION_DENIED:
                                this.customNotification('Permission Denied','User denied the request for Geolocation.')
                                break;
                            case err.POSITION_UNAVAILABLE:
                                this.customNotification('Position Unavailable','Location information is unavailable.')
                                break;
                            case err.TIMEOUT:
                                this.customNotification('Timeout','The request to get user location timed out.')
                                break;
                            case err.UNKNOWN_ERROR:
                                this.customNotification('Unknown Error','An unknown error occurred.')
                                break;
                        }
                        await this.searchReadEmployee();
                        await this.searchReadAttendanceLocation();
                    } finally {
                        resolve();
                    }
                }
            ));
        } finally {
            this.state.inFlight = false;
        }
    }
}

export const systrayAttendance = {
    Component: ActivityMenu,
};

registry.category("systray").remove("hr_attendance.attendance_menu")
registry.category("systray").add("bhs_hr_attendance.attendance_menu", systrayAttendance, { sequence: 101 });
