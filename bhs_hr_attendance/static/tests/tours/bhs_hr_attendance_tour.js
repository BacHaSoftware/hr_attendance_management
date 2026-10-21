import { registry } from "@web/core/registry";

/**
 * 1) An employee checks in at the "Company" location from the systray, then checks out.
 * The geolocation API is replaced by a fixed position (headless Chrome denies it).
 * The attendance values are checked on the Python side (tests/test_functional_ui.py).
 */
registry.category("web_tour.tours").add("bhs_hat_systray_tour", {
    steps: () => [
        {
            content: "Fixed position for the browser geolocation",
            trigger: ".o_main_navbar",
            run() {
                navigator.geolocation.getCurrentPosition = (success) =>
                    success({ coords: { latitude: 21.0285, longitude: 105.8542 } });
            },
        },
        {
            content: "Open the attendance systray (not checked in)",
            trigger: ".o_menu_systray i[aria-label='Attendance'].text-danger",
            run: "click",
        },
        {
            content: "Home location is listed",
            trigger: ".checkinButton:contains(Check in at Home)",
        },
        {
            content: "Check in at the main location",
            trigger: ".checkinButton.btn-success:contains(Check in at Company)",
            run: "click",
        },
        {
            content: "Checked in",
            trigger: ".o_menu_systray i[aria-label='Attendance'].text-success",
        },
        {
            content: "Check out",
            trigger: "button.btn-warning:contains(Check out)",
            run: "click",
        },
        {
            content: "Checked out",
            trigger: ".o_menu_systray i[aria-label='Attendance'].text-danger",
        },
    ],
});

/**
 * 2) The attendance administrator saves the IP settings (Attendances app settings).
 */
registry.category("web_tour.tours").add("bhs_hat_ip_settings_tour", {
    steps: () => [
        {
            content: "IP block of the module",
            trigger: ".settings h2:contains(Dynamic IP)",
        },
        {
            content: "Whitelist IP",
            trigger: ".o_field_widget[name=whitelist_ip] input",
            run: "edit ['117.6.134.241']",
        },
        {
            content: "Dynamic IP prefix",
            trigger: ".o_field_widget[name=list_dynamic_ip] input",
            run: "edit ['117.6.135.xxx']",
        },
        {
            content: "Save settings (after saving, core reloads the whole page)",
            trigger: ".o_form_button_save",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Settings reloaded with the saved value",
            trigger: ".o_field_widget[name=whitelist_ip] input:value(['117.6.134.241'])",
        },
    ],
});
