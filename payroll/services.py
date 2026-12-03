from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from .models import FiscalYear


ZERO = Decimal("0.00")
CENT = Decimal("0.01")
MONTHS = Decimal("12")
HUNDRED = Decimal("100")


class PayrollConfigurationError(ValueError):
    pass


@dataclass(frozen=True)
class PayrollLine:
    label: str
    amount: Decimal


@dataclass(frozen=True)
class PayrollResult:
    earnings: tuple[PayrollLine, ...]
    deductions: tuple[PayrollLine, ...]
    gross: Decimal
    monthly_taxable: Decimal
    annual_taxable: Decimal
    annual_tax: Decimal
    monthly_tds: Decimal
    total_deductions: Decimal
    net: Decimal
    employee_ssf: Decimal
    security_fund: Decimal
    employer_ssf: Decimal
    employer_cost: Decimal


def round_money(amount):
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def validate_tax_slabs(slabs):
    if not slabs or slabs[-1][0] is not None:
        raise PayrollConfigurationError("Tax slabs must end with an unlimited slab.")
    previous_limit = ZERO
    for upper_limit, _ in slabs[:-1]:
        if upper_limit is None or upper_limit <= previous_limit:
            raise PayrollConfigurationError("Tax slab ceilings must increase in position order.")
        previous_limit = upper_limit
    for _, rate in slabs:
        if not ZERO <= rate <= HUNDRED:
            raise PayrollConfigurationError("Tax rates must be between 0 and 100 percent.")


def annual_income_tax(taxable_income, slabs, *, first_slab_exempt=False):
    """Return the unrounded annual tax for ordered (ceiling, percentage) pairs."""
    slabs = list(slabs)
    validate_tax_slabs(slabs)
    lower_limit = ZERO
    tax = ZERO
    for index, (upper_limit, rate) in enumerate(slabs):
        slab_end = taxable_income if upper_limit is None else min(taxable_income, upper_limit)
        taxable_in_slab = max(ZERO, slab_end - lower_limit)
        if index != 0 or not first_slab_exempt:
            tax += taxable_in_slab * rate / HUNDRED
        if upper_limit is None or taxable_income <= upper_limit:
            break
        lower_limit = upper_limit
    return tax


def calculate_payroll(
    employee, month, *, reimbursements=ZERO, advance_recovery=ZERO, secret_salary=ZERO, fiscal_year=None
):
    """Calculate a preview using current records without writing payroll data."""
    if min(reimbursements, advance_recovery, secret_salary) < ZERO:
        raise ValueError("Reimbursements, advance recovery and secret salary must be nonnegative.")

    month = month.replace(day=1)
    try:
        settings = fiscal_year or FiscalYear.objects.get(start_month__lte=month, end_month__gte=month)
    except FiscalYear.DoesNotExist as exc:
        raise PayrollConfigurationError("No payroll settings cover this pay month.") from exc
    except FiscalYear.MultipleObjectsReturned as exc:
        raise PayrollConfigurationError("More than one fiscal year covers this pay month.") from exc

    if not settings.start_month <= month <= settings.end_month:
        raise PayrollConfigurationError("The selected fiscal year does not cover this pay month.")

    basic = employee.basic_salary
    has_ssf = employee.employment_type == employee.EmploymentType.SSF
    employee_ssf = round_money(basic * settings.employee_ssf_rate / HUNDRED) if has_ssf else ZERO
    employer_ssf = round_money(basic * settings.employer_ssf_rate / HUNDRED) if has_ssf else ZERO
    security_fund = round_money(basic * settings.security_fund_rate / HUNDRED)

    earnings = [PayrollLine("Basic salary", basic)]
    for assignment in employee.allowances.select_related("allowance"):
        earnings.append(PayrollLine(assignment.allowance.name, assignment.amount))
    overtime = employee.overtime_records.filter(month=month).first()
    if overtime:
        overtime_pay = round_money(overtime.hours * overtime.hourly_rate * settings.overtime_multiplier)
        earnings.append(PayrollLine("Overtime", overtime_pay))

    taxable_earnings = sum((line.amount for line in earnings), ZERO)
    reimbursements = round_money(reimbursements)
    if reimbursements:
        earnings.append(PayrollLine("Expense reimbursements", reimbursements))
    gross = taxable_earnings + reimbursements

    monthly_taxable = max(ZERO, taxable_earnings - employee_ssf)
    annual_taxable = monthly_taxable * MONTHS
    slabs = settings.tax_slabs.values_list("upper_limit", "rate")
    unrounded_tax = annual_income_tax(annual_taxable, slabs, first_slab_exempt=has_ssf)
    monthly_tds = round_money(unrounded_tax / MONTHS)

    deductions = [PayrollLine("Income tax (TDS)", monthly_tds), PayrollLine("Internal security fund", security_fund)]
    if has_ssf:
        deductions.insert(0, PayrollLine("Employee SSF", employee_ssf))
    total_deductions = sum((line.amount for line in deductions), ZERO)
    if total_deductions > gross:
        raise PayrollConfigurationError("Mandatory deductions exceed available earnings.")
    available_pay = gross - total_deductions
    recovery = min(available_pay, round_money(advance_recovery))
    if recovery:
        deductions.append(PayrollLine("Advance recovery", recovery))
        total_deductions += recovery

    return PayrollResult(
        earnings=tuple(earnings),
        deductions=tuple(deductions),
        gross=gross,
        monthly_taxable=monthly_taxable,
        annual_taxable=annual_taxable,
        annual_tax=round_money(unrounded_tax),
        monthly_tds=monthly_tds,
        total_deductions=total_deductions,
        net=gross - total_deductions,
        employee_ssf=employee_ssf,
        security_fund=security_fund,
        employer_ssf=employer_ssf,
        employer_cost=gross + employer_ssf + round_money(secret_salary),
    )
