# Architecture

The application runs locally on Django and SQLite. Django templates, project CSS, and two small JavaScript files handle the interface. It uses Django authentication and server-side staff and employee-ownership checks.

```mermaid
flowchart LR
  Staff --> Views[Staff dashboards and forms]
  Views --> Processing[Payroll processing]
  Processing --> Calculation[Decimal calculation service]
  Calculation --> Inputs[Rates and employee inputs]
  Processing --> Snapshots[Finalized snapshots and payment history]
  Staff --> Payslips[Payslips]
  Employee --> Ownership[Ownership check]
  Ownership --> Payslips
  Snapshots --> Payslips
  Payslips --> Output[Allowlisted HTML and offline samples]
```

- `config` holds URL routing and settings. `core` contains the dashboard and access checks. `employees` handles employee CRUD.
- `payroll/services.py` calculates tax and pay. `payroll/processing.py` selects eligible inputs, writes draft snapshots and finalizes payroll.
- Finalization claims the draft inside a transaction, validates employee eligibility and month order, recalculates inputs, writes the snapshot and records the payments together. Employer cost and secret pay are internal.
- The payslip renderer uses an allowlisted snapshot context for both authenticated and standalone HTML. Employee queries require an ownership link and finalized status. Browser print CSS handles A4 rendering.
- `prepare_demo` migrates, seeds, finalizes a clean demo month and exports sample HTML. Drafts already present in December require review before export.
