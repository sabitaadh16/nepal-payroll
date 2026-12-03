# Nepal Payroll

A local take-home project for managing fictional employee records, processing monthly Nepal payroll and generating printable payslips. It demonstrates fiscal-year tax configuration, SSF and Non-SSF handling, advances, reimbursements, dynamic allowances, and a staff-only compensation component.

## Stack and structure

Python 3.12, Django 5.2 and SQLite, with Django templates, local CSS and small JavaScript files. The application runs without external services.

| Path | Purpose |
| --- | --- |
| `config/` | Django settings and routes |
| `core/` | Dashboard and staff/employee access helpers |
| `employees/` | Employee records, CRUD, and seed command |
| `payroll/` | Payroll configuration, calculations, finalization, payslips, and management commands |
| `templates/`, `static/` | Application interface and A4 print styling |
| `*/migrations/`, `*/test*.py` | Database schema and automated verification |
| `docs/`, `sample_payslips/` | Technical notes, requirements audit, and exported samples |

## Install and run

Run commands from the project folder, with Python 3.12 available.

**Windows PowerShell with Conda**

```powershell
conda create -n payroll python=3.12 pip
conda activate payroll
python -m pip install -r requirements.txt
python manage.py prepare_demo
python manage.py runserver
```

Skip the create command if you already have a `payroll` environment.

**Windows PowerShell with Python venv**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py prepare_demo
.\.venv\Scripts\python.exe manage.py runserver
```

**Linux or macOS**

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py prepare_demo
python manage.py runserver
```

Open `http://127.0.0.1:8000/login/`. After dependency installation, `prepare_demo` is the single setup command. It applies migrations, runs `seed_demo`, finalizes the seeded December payroll on a clean database, and exports three standalone HTML payslips. Rerunning it preserves finalized records. For a seeded database with December left open for manual processing, use `python manage.py migrate` followed by `python manage.py seed_demo`.

To run a separate demo database without touching the default database, set `PAYROLL_DB_PATH` to a new SQLite path before startup. Use `python manage.py prepare_demo --output-dir <folder>` to send regenerated HTML to a separate folder.

## Demo credentials

| Demo account | Username | Password |
| --- | --- | --- |
| Administrator | `demo-admin` | `PayrollDemo2026!` |
| Employee DEMO-001 | `demo-employee-001` | `PayrollDemo2026!` |
| Employee DEMO-003 | `demo-employee-003` | `PayrollDemo2026!` |

These credentials are for the local fictional demo. Staff access is enforced server-side. Django Admin uses model permissions for management. An employee account is linked to a single employee and may view only their own finalized payroll details.

## Workflows

- **Dashboard** `/` shows employee counts, outstanding advances, recent runs, and totals across all finalized batches in the latest finalized pay month. Total, SSF and Non-SSF employee counts include inactive employees.
- **Employees** `/employees/` supports CRUD, search, and employment-type filtering. Employees with financial records or payroll history can be marked inactive. Dummy bank details are optional.
- **Allowances and overtime** `/payroll/allowances/` and `/payroll/overtime/` link to Django Admin management. Dearness and Conveyance use the same recurring assignment model as custom allowances. Overtime records contain one total of hours at one hourly rate per employee per month.
- **Reimbursements** `/payroll/reimbursements/` links to Django Admin. A one-time reimbursement applies in its effective month and can be finalized once. A recurring reimbursement applies from its effective month through its optional inclusive end month while active. Set an end month or mark it inactive to stop it. Finalized records retain their original amounts.
- **Salary advances** `/payroll/advances/` lets staff issue advances and see balances and recovery history.
- **Secret salary** is managed in Django Admin at `/admin/payroll/secretsalary/`. Staff payroll previews and internal records show its amount and include it in employer cost. Employee pages receive only the fields needed to show their own gross, deductions and net.
- **Payroll settings** `/payroll/settings/` lists fiscal years and rates. Edit a fiscal year and its tax slabs together in Django Admin.
- **Payroll preview** `/payroll/preview/` shows itemized payroll for one eligible employee and month. **Payroll runs** `/payroll/runs/` supports a batch preview, draft generation, review, finalization, and history. Open the finalized December 2026 run to see the seeded payroll inputs and results. Select all employees or one employment type.
- **My payroll** `/payroll/mine/` shows employee-owned finalized records. Both roles can open finalized payslips at `/payroll/payslips/`.

## Finalization rules

Draft generation and preview leave advance balances and reimbursement payments untouched. Finalization uses current inputs for the draft's employee list and fiscal year, rechecks eligibility, and snapshots the resulting employee details, rates, earnings, deductions, and costs. Review screens label draft net as before advance recovery. Discard a draft to rebuild its employee list if eligibility changes. Finalization commits the run, recoveries, and one-time payment markers in one transaction. Repeat requests cannot pay or recover twice. The database allows one payroll record per employee and Gregorian pay month, including drafts.

Employees must be active and have joined by the end of the selected month. Eligible employees receive full monthly salary without joining-date proration. FY 2083/84 covers August 2026 through July 2027 in the demo. Fiscal years use whole Gregorian pay months and have no mid-month split.

## Payroll formulas

- **Overtime** equals hours × hourly rate × the fiscal year's multiplier, initially 1.5. **Gross** equals basic salary + assigned monthly allowances + overtime + genuine expense reimbursements.
- **SSF** applies to SSF employees only. Employee SSF is initially 11% of basic salary and employer SSF is initially 20%. Employer SSF does not reduce net pay.
- **Taxable monthly earnings** equal basic salary + allowances + overtime − employee SSF, floored at zero. Genuine expense reimbursements and secret salary are excluded. Annual taxable income equals monthly taxable earnings × 12.
- **Income tax** applies progressively to annual taxable income. FY 2083/84 uses 1% for the first NPR 1,000,000, 10% for the next NPR 500,000, 20% for the next NPR 1,000,000, 27% for the next NPR 1,500,000, and 29% above NPR 4,000,000. SSF employees are exempt from the first slab only. Non-SSF employees pay all applicable slabs. Monthly TDS equals unrounded annual tax ÷ 12.
- **Internal security fund** is a separate deduction on basic salary for both employment types, initially 2%.
- **Advance balance** equals original principal less finalized recoveries. Eligible advances are recovered by issue date, then ID. Each recovery is capped by the monthly amount, outstanding balance, and remaining pay after mandatory deductions. Available pay includes reimbursements. Mandatory deductions above gross cause the calculation to fail.
- **Net pay** equals gross less employee SSF, TDS, security fund, and finalized advance recoveries. **Internal employer cost** equals gross + employer SSF + active secret salary. Secret salary is excluded from employee gross, net, SSF, and TDS. This exclusion is a hypothetical assignment rule. Real-world statutory payroll treatment requires separate compliance review.
- **Rounding** uses Decimal with ROUND_HALF_UP to NPR 0.01. Overtime and contributions round per line. Monthly TDS rounds after annual tax is divided by 12.

## Payslips and submission samples

Sign in as staff and open **Payslips** to search by snapshot employee name or ID and filter by pay month and employment type. A finalized run also links to each payslip. An employee can use **My payslips** to open their own finalized documents. The document uses finalized payroll values, masks the account number, and shows employer SSF separately for SSF employees.

Select **Print / Save as PDF** from a payslip, choose **Save as PDF**, set paper size to **A4**, keep the scale at **100%**, and turn **Headers and footers** off. Print styling hides the browser page's application controls. For an offline HTML sample, open the file in Chrome or Edge and press **Ctrl+P**, then use the same print settings.

The submission samples are in `sample_payslips/`, with both standalone HTML and PDF for each case.

| Sample base filename | Case |
| --- | --- |
| `2026-12-demo-001-ssf` | SSF, fixed and dynamic allowances, overtime, one-time reimbursement, and partial advance recovery |
| `2026-12-demo-003-non-ssf` | Non-SSF, monthly TDS, one-time reimbursement, and full advance recovery |
| `2026-12-demo-002-progressive-tax` | Higher-income SSF employee with progressive TDS, overtime, and recurring reimbursement |

For a manual demonstration on a database initialized with migrate and seed_demo only, sign in as `demo-admin`. At **Payroll Runs**, choose **December 2026**, **2083/84**, and **All employees**. Generate a draft, then finalize it. If December is already finalized, use the existing run. Export the finalized samples with:

```powershell
python manage.py export_sample_payslips
```

The command creates the three offline HTML samples. Repeating it reuses the existing finalized records. Use the browser print steps above to regenerate the matching PDF versions.

## Verify

```powershell
python manage.py check
python manage.py test
python manage.py makemigrations --check --dry-run
```

## Audit and limitations

- Verification on Windows using Python 3.12: 56 automated tests passed, Django system checks reported zero issues, and the migration dry run reported no changes. A separate empty SQLite database reproduced one December run, five finalized payroll records, two one-time payments, two advance recoveries, and three HTML files after two setup runs. All three supplied PDFs were verified as single-page A4 files, and their amounts reconciled to the finalized snapshots.
- [Requirements checklist](docs/requirements-checklist.md), [architecture](docs/architecture.md), [database design](docs/database-design.md) and [payroll calculations with a worked example](docs/payroll-calculations.md).
- Payroll finalization proceeds in month order per employee. Historical corrections, reversals and adjustment runs are outside this demo. Salary and allowance edits affect future calculations and any drafts finalized with those updated inputs. Finalized records keep the original values.
- Staff-only views, model permissions in Admin, employee ownership checks, and CSRF-protected POST forms secure the local workflows. Issued advances and finalized financial records are read-only in Django Admin. Use fictional data with the local settings and documented demo credentials.
- Future work could add controlled adjustments and approvals, effective-dated salary and allowance histories, richer audit logging, and automated PDF generation for larger payroll batches.