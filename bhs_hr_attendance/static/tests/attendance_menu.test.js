import { describe, expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { animationFrame, runAllTimers } from "@odoo/hoot-mock";
import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import {
    contains,
    defineModels,
    fields,
    models,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { ActivityMenu } from "@bhs_hr_attendance/components/attendance_menu/attendance_menu";

describe.current.tags("desktop");

class HrAttendanceLocation extends models.Model {
    _name = "hr.attendance.location";

    code = fields.Char();
    name = fields.Char();
    loc_class_name = fields.Char();
    main_location = fields.Boolean();

    _records = [
        { id: 1, code: "Company", name: "Company", loc_class_name: "location_vp1", main_location: true },
        { id: 2, code: "Home", name: "Home", loc_class_name: "location_home", main_location: false },
    ];
}

defineModels([HrAttendanceLocation]);
defineMailModels();

const SCHEDULE = { working_hour_from: 8.5, working_hour_to: 18, break_from: 12, break_to: 13.25 };

function employeeData(values) {
    return {
        id: 7,
        employee_name: "Test Employee",
        attendance_state: "checked_out",
        hours_today: 0,
        hours_previously_today: 0,
        last_attendance_worked_hours: 0,
        last_check_in: false,
        display_systray: true,
        attendance: { check_in: false, check_out: false, minutes_late: 0 },
        ...SCHEDULE,
        ...values,
    };
}

/**
 * Serialize a local wall time of the check-in day as the server does (UTC, "YYYY-MM-DD HH:mm:ss").
 * All 7 Date arguments are given: hoot does not shift explicit dates.
 */
function localCheckIn(hours, minutes) {
    return new Date(2025, 8, 1, hours, minutes, 0, 0).toISOString().replace("T", " ").slice(0, 19);
}

function mockGeolocation() {
    patchWithCleanup(navigator.geolocation, {
        getCurrentPosition(success) {
            success({ coords: { latitude: 21.0285, longitude: 105.8542 } });
        },
    });
}

test("check-in buttons are listed per attendance location", async () => {
    onRpc("/bhs_hr_attendance/attendance_user_data", () => employeeData());

    await mountWithCleanup(ActivityMenu);
    await contains("button:has(i[aria-label='Attendance'])").click();
    await waitFor(".checkinButton");

    expect(".checkinButton").toHaveCount(2);
    expect(".checkinButton:eq(0)").toHaveText("Check in at Company");
    expect(".checkinButton:eq(0)").toHaveClass("btn-success", { message: "main location" });
    expect(".checkinButton:eq(1)").toHaveText("Check in at Home");
    expect(".checkinButton:eq(1)").toHaveClass("btn-secondary");
    expect("i[aria-label='Attendance']").toHaveClass("text-danger");
    // Odoo 20 has no FontAwesome: icons are "oi" Material Symbols
    expect("i[aria-label='Attendance']").toHaveClass("oi");
    expect("i[aria-label='Attendance']").toHaveAttribute("data-icon", "circle");
    expect(".fa").toHaveCount(0);
});

test("the systray is hidden when attendance from systray is disabled", async () => {
    onRpc("/bhs_hr_attendance/attendance_user_data", () => employeeData({ display_systray: false }));

    await mountWithCleanup(ActivityMenu);
    await animationFrame();
    expect("i[aria-label='Attendance']").toHaveCount(0);
});

test("check in at a location sends the position and the location", async () => {
    mockGeolocation();
    let checkedIn = false;
    onRpc("/bhs_hr_attendance/attendance_user_data", () =>
        checkedIn
            ? employeeData({
                  attendance_state: "checked_in",
                  last_check_in: localCheckIn(8, 30),
                  attendance: { check_in: localCheckIn(8, 30), check_out: false, minutes_late: 0 },
              })
            : employeeData()
    );
    onRpc("/bhs_hr_attendance/systray_check_in_out", async (request) => {
        const { params } = await request.json();
        expect.step(`check in ${params.id_location} ${params.latitude} ${params.longitude}`);
        checkedIn = true;
        return {};
    });

    await mountWithCleanup(ActivityMenu);
    await contains("button:has(i[aria-label='Attendance'])").click();
    await contains(".checkinButton:contains(Company)").click();
    await runAllTimers(); // the click is debounced (200 ms)
    await expect.waitForSteps(["check in 1 21.0285 105.8542"]);
    await waitFor("i[aria-label='Attendance'].text-success");
});

test("late check-in shows the late minutes of the server and the end of the working day", async () => {
    mockGeolocation();
    onRpc("/bhs_hr_attendance/attendance_user_data", () =>
        employeeData({
            attendance_state: "checked_in",
            hours_today: 1.5,
            last_attendance_worked_hours: 1.5,
            last_check_in: localCheckIn(8, 50),
            attendance: { check_in: localCheckIn(8, 50), check_out: false, minutes_late: 20 },
        })
    );
    onRpc("/bhs_hr_attendance/systray_check_in_out", async (request) => {
        const { params } = await request.json();
        expect.step(`check out ${params.id_location}`);
        return {};
    });

    await mountWithCleanup(ActivityMenu);
    await contains("button:has(i[aria-label='Attendance'])").click();
    await waitFor("h6:contains(You checked in late)");
    expect("h6:contains(You checked in late) span.text-danger:eq(0)").toHaveText("20");
    expect("h6:contains(You need to work until) span.text-danger:last").toHaveText(
        // browser locale format, as computed by the systray
        new Date(2025, 8, 1, 18, 20, 0, 0).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    );
    expect(".checkinButton").toHaveCount(0);
    expect("button.btn-warning:contains(Check out) i.oi").toHaveAttribute("data-icon", "logout");

    await contains("button.btn-warning:contains(Check out)").click();
    await runAllTimers(); // the click is debounced (200 ms)
    await expect.waitForSteps(["check out undefined"]);
});

test("on-time check-in shows no late message", async () => {
    onRpc("/bhs_hr_attendance/attendance_user_data", () =>
        employeeData({
            attendance_state: "checked_in",
            last_check_in: localCheckIn(8, 25),
            attendance: { check_in: localCheckIn(8, 25), check_out: false, minutes_late: 0 },
        })
    );

    await mountWithCleanup(ActivityMenu);
    await contains("button:has(i[aria-label='Attendance'])").click();
    await waitFor("button.btn-warning:contains(Check out)");
    expect("h6:contains(You checked in late)").toHaveCount(0);
});

test("second attendance of the day shows the hours before and the total", async () => {
    onRpc("/bhs_hr_attendance/attendance_user_data", () =>
        employeeData({
            attendance_state: "checked_out",
            hours_today: 3.5,
            hours_previously_today: 3.5,
        })
    );

    await mountWithCleanup(ActivityMenu);
    await contains("button:has(i[aria-label='Attendance'])").click();
    await waitFor(".checkinButton");
    // Odoo 20 float_time formatter
    expect(".o_att_menu_container h2").toHaveText("3h 30m");
    expect(".checkinButton").toHaveCount(2);
});

for (const [branch, previousHours] of [["first attendance of the day", 0], ["second attendance of the day", 2]]) {
    test(`${branch}: a double click on a check-in button sends one check-in`, async () => {
        mockGeolocation();
        const pending = Promise.withResolvers();
        onRpc("/bhs_hr_attendance/attendance_user_data", () =>
            employeeData({ hours_today: previousHours, hours_previously_today: previousHours })
        );
        onRpc("/bhs_hr_attendance/systray_check_in_out", async (request) => {
            const { params } = await request.json();
            expect.step(`check in ${params.id_location}`);
            await pending.promise; // the first check-in is still running when the second click happens
            return {};
        });

        await mountWithCleanup(ActivityMenu);
        await contains("button:has(i[aria-label='Attendance'])").click();
        await contains(".checkinButton:contains(Company)").click();
        await runAllTimers();
        await contains(".checkinButton:contains(Company)").click();
        await runAllTimers();
        pending.resolve();
        await animationFrame();
        await runAllTimers();
        await expect.waitForSteps(["check in 1"]);
    });
}

test("after a geolocation error the next click checks in", async () => {
    let calls = 0;
    patchWithCleanup(navigator.geolocation, {
        getCurrentPosition(success, error) {
            calls++;
            if (calls === 1) {
                error({ code: 1, PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3, UNKNOWN_ERROR: 4 });
            } else {
                success({ coords: { latitude: 21.0285, longitude: 105.8542 } });
            }
        },
    });
    onRpc("/bhs_hr_attendance/attendance_user_data", () => employeeData());
    onRpc("/bhs_hr_attendance/systray_check_in_out", async (request) => {
        const { params } = await request.json();
        expect.step(`check in ${params.id_location}`);
        return {};
    });

    await mountWithCleanup(ActivityMenu);
    await contains("button:has(i[aria-label='Attendance'])").click();
    await contains(".checkinButton:contains(Company)").click();
    await runAllTimers();
    await animationFrame();
    await contains(".checkinButton:contains(Company)").click();
    await runAllTimers();
    await expect.waitForSteps(["check in 1"]);
    expect(calls).toBe(2);
});
