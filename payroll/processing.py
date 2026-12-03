from calendar import monthrange
from dataclasses import asdict, replace

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from employees.models import Employee

from .models import (
    AdvanceRecovery, OneTimePayment, PayrollRecord, PayrollRun, Reimbursement,
)
from .services import ZERO, PayrollConfigurationError, PayrollLine, calculate_payroll


def month_end(month):
    return month.replace(day=monthrange(month.year, month.month)[1])


def eligible_employees(month, employment_type=""):
    employees = Employee.objects.filter(is_active=True, joining_date__lte=month_end(month))
    if employment_type:
        employees = employees.filter(employment_type=employment_type)
    return employees


def active_for_month(records, month):
    return records.filter(is_active=True, effective_month__lte=month).filter(
        Q(end_month__isnull=True) | Q(end_month__gte=month)
    )


def prepare_payroll(employee, month, fiscal_year=None):
    month = month.replace(day=1)
    reimbursements = list(
        active_for_month(employee.reimbursements, month).filter(payment__isnull=True).filter(
            Q(kind=Reimbursement.Type.RECURRING)
            | Q(kind=Reimbursement.Type.ONE_TIME, effective_month=month)
        ).order_by("pk")
    )
    secret_salary = active_for_month(employee.secret_salaries, month).aggregate(
        total=Sum("amount", default=0)
    )["total"]
    result = calculate_payroll(
        employee, month, fiscal_year=fiscal_year,
        reimbursements=sum((item.amount for item in reimbursements), ZERO),
        secret_salary=secret_salary,
    )
    if reimbursements:
        lines = tuple(
            PayrollLine(f"{item.get_kind_display()} reimbursement: {item.description}", item.amount)
            for item in reimbursements
        )
        base_lines = result.earnings[:-1] if any(item.amount for item in reimbursements) else result.earnings
        result = replace(result, earnings=base_lines + lines)
    return result, reimbursements, secret_salary


def plan_recoveries(employee, month, available_pay):
    planned = []
    advances = employee.advances.filter(issue_date__lte=month_end(month)).annotate(
        recovered=Sum("recoveries__amount", default=0)
    ).order_by("issue_date", "pk")
    for advance in advances:
        outstanding = advance.original_amount - advance.recovered
        amount = min(outstanding, advance.monthly_recovery, available_pay)
        if amount > ZERO:
            planned.append((advance, amount))
            available_pay -= amount
        if available_pay <= ZERO:
            break
    return planned


def snapshot(employee, result, secret_salary, fiscal_year, recoveries=()):
    recovery = sum((amount for _, amount in recoveries), ZERO)
    deductions = list(result.deductions)
    if recovery:
        deductions.append(PayrollLine("Advance recovery", recovery))
    return {
        "employee_snapshot": {
            "employee_id": employee.employee_id,
            "name": employee.name,
            "department": employee.department,
            "designation": employee.designation,
            "employment_type": employee.get_employment_type_display(),
            "basic_salary": employee.basic_salary,
            "joining_date": employee.joining_date,
            "bank_name": employee.bank_name,
            "bank_account_number": employee.bank_account_number,
            "is_active": employee.is_active,
        },
        "configuration": {
            "fiscal_year": fiscal_year.name,
            "employee_ssf_rate": fiscal_year.employee_ssf_rate,
            "employer_ssf_rate": fiscal_year.employer_ssf_rate,
            "security_fund_rate": fiscal_year.security_fund_rate,
            "overtime_multiplier": fiscal_year.overtime_multiplier,
            "tax_slabs": list(fiscal_year.tax_slabs.values("position", "upper_limit", "rate")),
        },
        "earnings": [asdict(line) for line in result.earnings],
        "deductions": [asdict(line) for line in deductions],
        "gross": result.gross,
        "employee_ssf": result.employee_ssf,
        "employer_ssf": result.employer_ssf,
        "tds": result.monthly_tds,
        "security_fund": result.security_fund,
        "advance_recovery": recovery,
        "net": result.net - recovery,
        "secret_salary": secret_salary,
        "employer_cost": result.employer_cost,
    }


def prepare_batch(month, fiscal_year, employment_type):
    employees = eligible_employees(month, employment_type)
    batch = []
    for employee in employees:
        result, _, secret_salary = prepare_payroll(employee, month, fiscal_year)
        batch.append((employee, result, secret_salary))
    if not batch:
        raise PayrollConfigurationError("No eligible employees match this pay period and filter.")
    return batch


def preview_run(month, fiscal_year, employment_type):
    return [(employee, result) for employee, result, _ in prepare_batch(month, fiscal_year, employment_type)]


def create_draft(month, fiscal_year, employment_type=""):
    month = month.replace(day=1)
    try:
        with transaction.atomic():
            run = PayrollRun.objects.create(month=month, fiscal_year=fiscal_year, employment_type=employment_type)
            results = prepare_batch(month, fiscal_year, employment_type)
            employee_ids = [employee.pk for employee, _, _ in results]
            if PayrollRecord.objects.filter(month=month, employee_id__in=employee_ids).exists():
                raise PayrollConfigurationError("An employee already has a payroll record for this month.")
            for employee, result, secret_salary in results:
                PayrollRecord.objects.create(
                    run=run, employee=employee, month=month,
                    **snapshot(employee, result, secret_salary, fiscal_year),
                )
    except IntegrityError as exc:
        raise PayrollConfigurationError("Payroll could not be saved. Check for an existing run for this month.") from exc
    return run


@transaction.atomic
def finalize_run(run_id):
    # Claim the draft with a write first. Concurrent attempts cannot finalize it twice.
    claimed = PayrollRun.objects.filter(pk=run_id, status=PayrollRun.Status.DRAFT).update(
        status=PayrollRun.Status.FINALIZED, finalized_at=timezone.now()
    )
    if not claimed:
        return False

    run = PayrollRun.objects.select_related("fiscal_year").get(pk=run_id)
    if PayrollRecord.objects.filter(
        month__gt=run.month,
        run__status=PayrollRun.Status.FINALIZED,
        employee_id__in=run.records.values("employee_id"),
    ).exists():
        raise PayrollConfigurationError(
            "A later month is already finalized for an employee in this run. Payroll must finalize in month order."
        )
    employees = eligible_employees(run.month, run.employment_type)
    for record in run.records.select_related("employee"):
        if not employees.filter(pk=record.employee_id).exists():
            raise PayrollConfigurationError(f"{record.employee} is no longer eligible. Discard and rebuild this draft.")
        result, reimbursements, secret_salary = prepare_payroll(record.employee, run.month, run.fiscal_year)
        recoveries = plan_recoveries(record.employee, run.month, result.net)
        values = snapshot(record.employee, result, secret_salary, run.fiscal_year, recoveries)
        for field, value in values.items():
            setattr(record, field, value)
        record.save(update_fields=list(values))
        AdvanceRecovery.objects.bulk_create(
            AdvanceRecovery(advance=advance, payroll_record=record, amount=amount)
            for advance, amount in recoveries
        )
        OneTimePayment.objects.bulk_create(
            OneTimePayment(reimbursement=item, payroll_record=record)
            for item in reimbursements if item.kind == Reimbursement.Type.ONE_TIME
        )
    return True
