# Odoo Mates HR

[![CI](https://github.com/odoomates/hr/actions/workflows/ci.yml/badge.svg?branch=20.0)](https://github.com/odoomates/hr/actions/workflows/ci.yml)
[![License: LGPL-3](https://img.shields.io/badge/license-LGPL--3-blue.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/odoomates/hr?style=flat)](https://github.com/odoomates/hr/stargazers)
[![Forks](https://img.shields.io/github/forks/odoomates/hr?style=flat)](https://github.com/odoomates/hr/network/members)
[![Contributors](https://img.shields.io/github/contributors/odoomates/hr)](https://github.com/odoomates/hr/graphs/contributors)
[![Last commit](https://img.shields.io/github/last-commit/odoomates/hr/20.0)](https://github.com/odoomates/hr/commits/20.0)

The HR suite of Odoo Mates for **Odoo 20 Community**: payroll, time and attendance, shifts, employee
self-service and the whole employee lifecycle, with or without Accounting.

Every module works on its own and installs only what it needs. Download **Odoo 20 HRMS - Odoo Mates**
(`om_hrms`) from the [Odoo App Store](https://apps.odoo.com/apps/modules/20.0/om_hrms) to get the whole suite at
once, then install only the modules you need, e.g. HR Loans alone. The links between modules, e.g. loans deducted
from the payslips, install by themselves once both sides are there.

## Requirements

- Odoo 20.0 Community Edition. No Enterprise module and no external Python library.
- The apps for any business the HR modules build on, from the
  [Odoo Mates apps](https://github.com/odoomates/odooapps) (free, LGPL-3): Approvals (`om_approval`), Documents
  (`om_document`), File Layouts (`om_file_layout`), Print Templates (`om_print_template`,
  `om_print_template_document`) and Sign (`om_sign`, `om_sign_print_template`).
- Accounting is optional: the accounting links (payroll entries, loans in accounting, salary payments) install
  when Accounting is there.

## Modules

### Payroll

| Module | What it does |
|---|---|
| `om_hr_payroll` | Salary structures, rules, components, parameters and brackets; payslips and batches; pay on the working schedule or on work entries, attendances and time off, monthly or hourly; retro pay; My Payslips for the employees |
| `om_hr_payroll_account` | Journal entries of the payslips and the salary payments (installs Accounting) |
| `om_hr_payroll_adjustment` | Bonuses, commissions, fines, court deductions: once, for some months or until a total, fixed or a percentage, each type on its own payslip line |
| `om_hr_payroll_export` | Salary transfer files in the layout of your bank (CSV, fixed width, Excel), e.g. WPS; on File Layouts (`om_file_layout`, in [odooapps](https://github.com/odoomates/odooapps)) |
| `om_hr_overtime_payroll` | Validated overtime paid at the rate of each time rule |
| `om_hr_shift_payroll` | Shift allowances, e.g. a night shift allowance |
| `om_hr_lateness_payroll` | Lateness penalties of the month taken off the payslips |

### Time, attendance and shifts

| Module | What it does |
|---|---|
| `om_hr_shift` | Shift templates, a roster on the planning Gantt chart, rotations, open shifts, shift swaps and availability, with checks for time off, rest and weekly hours; published shifts become the working schedule |
| `om_hr_lateness` | Late arrivals and early departures against the schedule, grace minutes, a penalty matrix, warnings and excuses |
| `om_hr_overtime_request` | Overtime authorised in advance; beyond it, the manager accepts or rejects it |
| `om_hr_biometric` | ZKTeco and eSSL biometric devices: punches pushed to Odoo (ADMS), check-in and check-out modes, device users, fingerprints, daily and absence reports |
| `om_hr_biometric_zk` | The same devices read by Odoo over the network (TCP/UDP port 4370), for devices without ADMS |
| `om_hr_biometric_shift` | Punches read against the published shifts, so a missed punch does not turn the day around (bridge) |

### Employee lifecycle

| Module | What it does |
|---|---|
| `om_hr_loan` | Loans and salary advances, approved and repaid in installments (with `om_hr_loan_payroll`, `om_hr_loan_account`) |
| `om_hr_exit`, `om_hr_gratuity`, `om_hr_exit_payroll` | Resignations and terminations, clearance checklist, end of service gratuity, final settlement with leave encashment |
| `om_hr_appraisal` | Self assessment, manager review, goals, probation reviews, review cycles, goal alignment, one-on-ones, 9-box and calibration |
| `om_hr_appraisal_survey` | 360 feedback on a survey: peers, reports and others answer, the employee reads the combined answers |
| `om_hr_compensation`, `om_hr_compensation_appraisal` | Salary grades and bands, compa-ratio, merit cycles with department budgets and a merit matrix from the ratings |
| `om_hr_survey` | Anonymous pulse surveys and eNPS: one-time links, results by department from five answers (installs Surveys) |
| `om_hr_asset` | Assets in the hands of the employees, handover forms, charges for lost assets (installs Maintenance) |
| `om_hr_reminder` | Birthdays, work anniversaries and probation ends through the Automation Rules |

### Documents, letters and approvals

| Module | What it does |
|---|---|
| `om_hr_document` | Documents with expiry dates and reminders: passports, visas, permits, IDs; on Documents (`om_document`, in [odooapps](https://github.com/odoomates/odooapps)) |
| `om_hr_certificate` | Certificates and letters from templates: salary, employment, experience, NOC, with an optional verification QR code; on Print Templates (`om_print_template`, in [odooapps](https://github.com/odoomates/odooapps)) |
| `om_hr_recruitment_offer` | Job offers approved, signed by the company and the candidate, turned into the contract (installs Recruitment) |
| `om_hr_preboarding` and `om_hr_preboarding_*` | New hires get ready before day one: details reviewed by HR, bank account, documents, policies, buddy |
| `om_hr_sign` | Contracts signed by the employee and the manager; policies read and agreed, or signed, version after version; on Sign (`om_sign`, `om_sign_print_template`, in [odooapps](https://github.com/odoomates/odooapps)) |
| `om_hr_approval` | HR approvers (manager, department, coach, HR) in the approval flows, and HR requests; on Approvals (`om_approval`, in [odooapps](https://github.com/odoomates/odooapps)) |

### Self-service and dashboards

| Module | What it does |
|---|---|
| `om_hr_base` | My HR for the employees: their payslips, loans, documents, shifts, requests and the celebrations of the month |
| `om_hr_portal` and `om_hr_portal_*` | The same on the website portal, for employees without a backend user |
| `om_spreadsheet_hr*` | Workforce, Payroll, Time Off and Attendance, Talent, Compliance and Biometric Attendance dashboards |

## Installation

1. Clone the branch of your Odoo version of this repository and of the Odoo Mates apps, which hold Approvals,
   Documents, File Layouts, Print Templates and Sign, into folders of your addons path:
   `git clone -b 20.0 https://github.com/odoomates/hr.git`
   `git clone -b 20.0 https://github.com/odoomates/odooapps.git`
2. Update the Apps list and install the modules you need. Installing **Odoo 20 HRMS - Odoo Mates** itself
   installs every module at once.

## Tests

Every push and pull request runs the checks shared by the Odoo Mates repositories
([odoomates/mergebot](https://github.com/odoomates/mergebot), called from `.github/workflows/ci.yml`): ruff and
pylint-odoo, then the tests of every module with demo data, with and without Accounting, against the latest Odoo
20.0. A test failing, or a warning or an error in the log, fails the check. The upgrade check installs the version
before the change and upgrades it to the new one, as the existing users do. A pull request is also checked for
its commit messages, security, the Odoo guidelines, the Odoo Apps store, code of another Odoo version and the
linter of Odoo. Every week, each module is also installed alone with its tests, and the last release tagged
upgrades to the current code (`.github/workflows/weekly.yml`).

Run the same locally, on a PostgreSQL server you can create databases on, from this repository, with
[odoomates/mergebot](https://github.com/odoomates/mergebot) cloned next to it:

```
ODOO_PATH=/path/to/odoo PYTHON=/path/to/odoo/venv/bin/python3 PGUSER=odoo PGPASSWORD=odoo \
    ../mergebot/ci/scripts/run_odoo_tests.sh test_hr om_hrms
```

## Contributing

You are welcome to help: try the apps and report what you find, review the pull requests, fix a bug, translate
the apps into your language, improve the documentation. New to it? Ask, and we guide you. Read
[CONTRIBUTING.md](CONTRIBUTING.md) to start, and follow the [Code of Conduct](CODE_OF_CONDUCT.md).

- Bugs and ideas: [issues](https://github.com/odoomates/hr/issues/new/choose) or odoomates@gmail.com
- Security problems: privately, as in [SECURITY.md](SECURITY.md)
- Help with a module: [SUPPORT.md](SUPPORT.md)

If you love it, let us know: star the repository and rate the apps on the Odoo App Store.

New here? Look for issues labelled
[good first issue](https://github.com/odoomates/hr/labels/good%20first%20issue).

## Contributors

Thank you to everyone who has contributed to these apps.

[![Contributors](https://contrib.rocks/image?repo=odoomates/hr)](https://github.com/odoomates/hr/graphs/contributors)

## Star history

[![Star history](https://api.star-history.com/svg?repos=odoomates/hr&type=Date)](https://star-history.com/#odoomates/hr&Date)

## Support

Always your Odoo Mates — odoomates@gmail.com. License: [LGPL-3](LICENSE).
