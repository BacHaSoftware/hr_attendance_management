# Odoo 20 release notes

## 20.0.1.0.4

- New install supports attendance locations, IP restrictions, late minutes, time off links, and automatic checkout.
- Automatic checkout tests account for Odoo 20 time rules splitting a source attendance into output records.
- Test employees have contracts effective before dated attendance fixtures.

### Verification — 2026-12-18

| Edition | Result |
| --- | --- |
| CE | 99 passed, 0 failed, 0 errors; fresh install and functional tests |
| EE | 99 passed, 0 failed, 0 errors; fresh install and functional tests |

Browser tour, attendance menu JavaScript tests, access rules, cron, and time off flows ran in these suites.
