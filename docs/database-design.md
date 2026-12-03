# Database design

```mermaid
erDiagram
  USER ||--o| EMPLOYEE_ACCESS : links
  EMPLOYEE ||--o| EMPLOYEE_ACCESS : owns
  EMPLOYEE ||--o{ EMPLOYEE_ALLOWANCE : receives
  ALLOWANCE ||--o{ EMPLOYEE_ALLOWANCE : defines
  EMPLOYEE ||--o{ OVERTIME : records
  EMPLOYEE ||--o{ REIMBURSEMENT : receives
  EMPLOYEE ||--o{ SECRET_SALARY : receives
  EMPLOYEE ||--o{ ADVANCE : receives
  FISCAL_YEAR ||--o{ TAX_SLAB : defines
  FISCAL_YEAR ||--o{ PAYROLL_RUN : configures
  EMPLOYEE ||--o{ PAYROLL_RECORD : owns
  PAYROLL_RUN ||--o{ PAYROLL_RECORD : contains
  ADVANCE ||--o{ ADVANCE_RECOVERY : repays
  PAYROLL_RECORD ||--o{ ADVANCE_RECOVERY : commits
  REIMBURSEMENT ||--o| ONE_TIME_PAYMENT : marks
  PAYROLL_RECORD ||--o{ ONE_TIME_PAYMENT : commits
```

- Employee IDs are unique. Allowance assignments are unique by employee and allowance. Overtime is unique by employee and month.
- Fiscal years hold effective month ranges and configurable rates. Tax slabs have a unique position within their fiscal year and cumulative ceilings.
- Payroll records are unique per employee and month. Run and record months are stored as first-of-month dates. A finalized record stores identity, type, pay lines, tax configuration and totals as snapshots. Staff can read these audit records through Django Admin.
- Advance balances are derived from principal less finalized recoveries. Each record can recover a given advance once. One-time payments use a one-to-one link to the reimbursement.
- Financial foreign keys protect referenced employees, paid advances, and paid one-time reimbursements from accidental deletion. Application authorization and write paths protect finalized history. SQLite administrators with direct database access retain full control.
