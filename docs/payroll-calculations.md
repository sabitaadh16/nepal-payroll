# Payroll calculations

The assignment's FY 2083/84 configuration uses progressive annual taxable income brackets in NPR.

| Annual taxable income portion | Rate |
| --- | ---: |
| First 1,000,000 | 1% |
| Next 500,000 | 10% |
| Next 1,000,000 | 20% |
| Next 1,500,000 | 27% |
| Above 4,000,000 | 29% |

Monthly taxable income is basic salary plus allowances and overtime, less employee SSF, floored at zero. Annualize by multiplying by 12. SSF employees are exempt from the initial 1% slab only. Apply each higher rate to its own slice, divide annual tax by 12 and round monthly TDS to two decimals. For Non-SSF employees, annual tax at the four ceilings is NPR 10,000, 60,000, 260,000 and 665,000. For SSF employees, each corresponding total is NPR 10,000 lower.

Employee SSF is 11% of basic pay and employer SSF is 20% of basic pay for enrolled employees. The internal fund is 2% of basic pay for both groups. Employer SSF is excluded from deductions. Genuine reimbursements enter gross and net and are excluded from taxable income. Secret salary enters internal employer cost only. All calculations use Decimal with half-up money rounding.

## Worked example · DEMO-002, December 2026

| Step | NPR |
| --- | ---: |
| Basic salary | 95,000.00 |
| Dearness + Conveyance | 5,500.00 |
| Overtime, 8 hours × 500 × 1.5 | 6,000.00 |
| Recurring internet reimbursement | 1,200.00 |
| Gross | 107,700.00 |
| Employee SSF, 95,000 × 11% | 10,450.00 |
| Monthly taxable, 106,500 − 10,450 | 96,050.00 |
| Annual taxable, 96,050 × 12 | 1,152,600.00 |
| Annual tax, first 1,000,000 exempt then 152,600 × 10% | 15,260.00 |
| Monthly TDS, 15,260 ÷ 12 | 1,271.67 |
| Internal fund, 95,000 × 2% | 1,900.00 |
| Net, 107,700 − 10,450 − 1,271.67 − 1,900 | 94,078.33 |
| Employer SSF, 95,000 × 20% | 19,000.00 |
| Internal employer cost | 126,700.00 |

The independent calculation matches the [actual sample](../sample_payslips/2026-12-demo-002-progressive-tax.pdf). Finalized payroll proceeds in month order per employee so later recoveries cannot reduce earlier advance availability. Full-month salary and Gregorian period selection are demonstration assumptions. Secret salary treatment is a hypothetical assignment rule and is not a recommendation for statutory payroll compliance.
