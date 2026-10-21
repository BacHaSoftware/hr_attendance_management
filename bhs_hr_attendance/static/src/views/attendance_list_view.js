import { patch } from '@web/core/utils/patch';
import { AttendanceListModel } from "@hr_attendance/views/attendance_list_view";

//TODO: Need to delete this to work with enterprise modules
patch(AttendanceListModel.prototype, {
    async load(params = {}) {
        // Fix the error when deleting attendance records (no domain given).
        if (!params.domain) {
            params.domain = [];
        }
        const activeDomainParam = params.domain.some((index) => Array.isArray(index) && index[0] == "employee_id.active");

        if (!activeDomainParam) {
            params.domain.push(["employee_id.active", "=", true]);
        }
        return super.load(params);
    }
});