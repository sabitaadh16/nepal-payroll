from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model

from .models import (
    Advance, Allowance, EmployeeAccess, EmployeeAllowance, FiscalYear,
    Overtime, Reimbursement, SecretSalary, TaxSlab,
)


def seed_payroll_demo(employees):
    fiscal_year, created = FiscalYear.objects.get_or_create(
        name="2083/84",
        defaults={"start_month": date(2026, 8, 1), "end_month": date(2027, 7, 1)},
    )
    if created:
        slabs = [
            ("1000000", "1"),
            ("1500000", "10"),
            ("2500000", "20"),
            ("4000000", "27"),
            (None, "29"),
        ]
        for position, (limit, rate) in enumerate(slabs, start=1):
            TaxSlab.objects.create(
                fiscal_year=fiscal_year,
                position=position,
                upper_limit=Decimal(limit) if limit is not None else None,
                rate=Decimal(rate),
            )

    dearness, _ = Allowance.objects.get_or_create(name="Dearness")
    conveyance, _ = Allowance.objects.get_or_create(name="Conveyance")
    transport, _ = Allowance.objects.get_or_create(name="Transport Allowance")

    for employee in employees:
        for allowance, amount in ((dearness, "3500"), (conveyance, "2000")):
            EmployeeAllowance.objects.get_or_create(
                employee=employee, allowance=allowance, defaults={"amount": Decimal(amount)}
            )

    EmployeeAllowance.objects.get_or_create(
        employee=employees[0], allowance=transport, defaults={"amount": Decimal("1250")}
    )
    for employee, hours, rate in (
        (employees[0], "6.50", "350.00"),
        (employees[1], "8.00", "500.00"),
        (employees[2], "4.25", "275.00"),
    ):
        Overtime.objects.get_or_create(
            employee=employee, month=date(2026, 12, 1),
            defaults={"hours": Decimal(hours), "hourly_rate": Decimal(rate)},
        )

    seed_processing_demo(employees)


def seed_processing_demo(employees):
    first, second, third = employees[:3]
    december = date(2026, 12, 1)
    Advance.objects.get_or_create(
        employee=first, issue_date=date(2026, 11, 15),
        defaults={"original_amount": Decimal("15000"), "monthly_recovery": Decimal("5000")},
    )
    Advance.objects.get_or_create(
        employee=third, issue_date=date(2026, 11, 20),
        defaults={"original_amount": Decimal("2400"), "monthly_recovery": Decimal("2400")},
    )

    for employee, description, kind, amount in (
        (first, "Client visit expenses", Reimbursement.Type.ONE_TIME, "2300"),
        (third, "Equipment expense", Reimbursement.Type.ONE_TIME, "1750"),
        (second, "Internet expense", Reimbursement.Type.RECURRING, "1200"),
    ):
        Reimbursement.objects.get_or_create(
            employee=employee, description=description, effective_month=december,
            defaults={"kind": kind, "amount": Decimal(amount)},
        )
    for employee, amount in ((first, "5500"), (third, "3250")):
        SecretSalary.objects.get_or_create(
            employee=employee, description="Internal retention component", effective_month=december,
            defaults={"amount": Decimal(amount)},
        )

    user_model = get_user_model()
    if not user_model.objects.filter(username="demo-admin").exists():
        user_model.objects.create_superuser("demo-admin", password="PayrollDemo2026!")
    for employee, username in ((first, "demo-employee-001"), (third, "demo-employee-003")):
        if not user_model.objects.filter(username=username).exists():
            user = user_model.objects.create_user(username, password="PayrollDemo2026!")
            EmployeeAccess.objects.create(user=user, employee=employee)
