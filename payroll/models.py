from decimal import Decimal

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from employees.models import Employee


NON_NEGATIVE = MinValueValidator(Decimal("0"))
PERCENT_VALIDATORS = [NON_NEGATIVE, MaxValueValidator(Decimal("100"))]


class FiscalYear(models.Model):
    name = models.CharField(max_length=20, unique=True)
    start_month = models.DateField(help_text="First day of the first included Gregorian month.")
    end_month = models.DateField(help_text="First day of the last included Gregorian month.")
    employee_ssf_rate = models.DecimalField(max_digits=5, decimal_places=2, default=11, validators=PERCENT_VALIDATORS)
    employer_ssf_rate = models.DecimalField(max_digits=5, decimal_places=2, default=20, validators=PERCENT_VALIDATORS)
    security_fund_rate = models.DecimalField(max_digits=5, decimal_places=2, default=2, validators=PERCENT_VALIDATORS)
    overtime_multiplier = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("1.5"), validators=[NON_NEGATIVE])

    class Meta:
        ordering = ["-start_month"]

    def clean(self):
        super().clean()
        if not self.start_month or not self.end_month:
            return
        if self.start_month.day != 1 or self.end_month.day != 1:
            raise ValidationError("Use the first day of each included month.")
        if self.end_month < self.start_month:
            raise ValidationError("The last month must be on or after the first month.")
        overlaps = FiscalYear.objects.filter(
            start_month__lte=self.end_month, end_month__gte=self.start_month
        ).exclude(pk=self.pk)
        if overlaps.exists():
            raise ValidationError("These months overlap with another fiscal year.")

    def __str__(self):
        return self.name


class TaxSlab(models.Model):
    fiscal_year = models.ForeignKey(FiscalYear, on_delete=models.CASCADE, related_name="tax_slabs")
    position = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    upper_limit = models.DecimalField(
        max_digits=14, decimal_places=2, blank=True, null=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Cumulative annual income ceiling in NPR. Leave blank for the final slab.",
    )
    rate = models.DecimalField(max_digits=5, decimal_places=2, validators=PERCENT_VALIDATORS)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["fiscal_year", "position"], name="unique_tax_slab_position"),
        ]

    def __str__(self):
        return f"{self.fiscal_year} slab {self.position}"


class Allowance(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class EmployeeAllowance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="allowances")
    allowance = models.ForeignKey(Allowance, on_delete=models.CASCADE, related_name="assignments")
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[NON_NEGATIVE])

    class Meta:
        ordering = ["allowance__name"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "allowance"], name="unique_employee_allowance"),
        ]

    def __str__(self):
        return f"{self.employee} / {self.allowance}"


class Overtime(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="overtime_records")
    month = models.DateField(
        help_text="Use the first day of the Gregorian pay month.",
    )
    hours = models.DecimalField(max_digits=7, decimal_places=2, validators=[NON_NEGATIVE])
    hourly_rate = models.DecimalField(max_digits=12, decimal_places=2, validators=[NON_NEGATIVE])

    class Meta:
        ordering = ["-month", "employee__employee_id"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "month"], name="unique_employee_overtime_month"),
        ]

    def clean(self):
        super().clean()
        if self.month and self.month.day != 1:
            raise ValidationError({"month": "Use the first day of the pay month."})

    def __str__(self):
        return f"{self.employee} / {self.month:%Y-%m}"


class EmployeeAccess(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    employee = models.OneToOneField(Employee, on_delete=models.CASCADE)

    def __str__(self):
        return str(self.employee)


class Advance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="advances")
    original_amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[NON_NEGATIVE])
    issue_date = models.DateField()
    monthly_recovery = models.DecimalField(max_digits=12, decimal_places=2, validators=[NON_NEGATIVE])

    class Meta:
        ordering = ["issue_date", "pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(original_amount__gte=0, monthly_recovery__gte=0), name="advance_nonnegative"),
        ]

    @property
    def outstanding_balance(self):
        recovered = self.recoveries.aggregate(total=models.Sum("amount", default=0))["total"]
        return Decimal(self.original_amount) - recovered

    def __str__(self):
        return f"{self.employee} / {self.issue_date}"


def validate_months(start, end):
    if (start and start.day != 1) or (end and end.day != 1):
        raise ValidationError("Enter the first day of each pay month.")
    if start and end and end < start:
        raise ValidationError("The end month must be on or after the effective month.")


class Reimbursement(models.Model):
    class Type(models.TextChoices):
        ONE_TIME = "once", "One-time"
        RECURRING = "recurring", "Recurring"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="reimbursements")
    description = models.CharField(max_length=150)
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[NON_NEGATIVE])
    kind = models.CharField(max_length=9, choices=Type.choices)
    effective_month = models.DateField(help_text="Use the first day of the pay month.")
    end_month = models.DateField(blank=True, null=True, help_text="Last eligible month, inclusive.")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="reimbursement_nonnegative"),
        ]

    def clean(self):
        super().clean()
        validate_months(self.effective_month, self.end_month)

    def __str__(self):
        return f"{self.employee} / {self.description}"


class SecretSalary(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="secret_salaries")
    description = models.CharField(max_length=150)
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[NON_NEGATIVE])
    effective_month = models.DateField(help_text="Use the first day of the pay month.")
    end_month = models.DateField(blank=True, null=True, help_text="Last eligible month, inclusive.")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="secret_salary_nonnegative"),
        ]

    def clean(self):
        super().clean()
        validate_months(self.effective_month, self.end_month)

    def __str__(self):
        return f"{self.employee} / {self.description}"


class PayrollRun(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        FINALIZED = "finalized", "Finalized"

    month = models.DateField()
    fiscal_year = models.ForeignKey(FiscalYear, on_delete=models.PROTECT)
    employment_type = models.CharField(max_length=7, choices=Employee.EmploymentType.choices, blank=True)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    finalized_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-month", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(month__day=1), name="payroll_run_month_start"),
        ]

    def __str__(self):
        return f"{self.month:%Y-%m} / Run {self.pk}"


class PayrollRecord(models.Model):
    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name="records")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT)
    month = models.DateField()
    employee_snapshot = models.JSONField(encoder=DjangoJSONEncoder)
    configuration = models.JSONField(encoder=DjangoJSONEncoder)
    earnings = models.JSONField(encoder=DjangoJSONEncoder)
    deductions = models.JSONField(encoder=DjangoJSONEncoder)
    gross = models.DecimalField(max_digits=24, decimal_places=2)
    employee_ssf = models.DecimalField(max_digits=24, decimal_places=2)
    employer_ssf = models.DecimalField(max_digits=24, decimal_places=2)
    tds = models.DecimalField(max_digits=24, decimal_places=2)
    security_fund = models.DecimalField(max_digits=24, decimal_places=2)
    advance_recovery = models.DecimalField(max_digits=24, decimal_places=2)
    net = models.DecimalField(max_digits=24, decimal_places=2)
    secret_salary = models.DecimalField(max_digits=24, decimal_places=2)
    employer_cost = models.DecimalField(max_digits=24, decimal_places=2)

    class Meta:
        ordering = ["employee_id"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "month"], name="unique_employee_payroll_month"),
            models.CheckConstraint(condition=models.Q(month__day=1), name="payroll_record_month_start"),
        ]

    def __str__(self):
        return f"{self.employee_snapshot['name']} / {self.month:%Y-%m}"


class AdvanceRecovery(models.Model):
    advance = models.ForeignKey(Advance, on_delete=models.PROTECT, related_name="recoveries")
    payroll_record = models.ForeignKey(PayrollRecord, on_delete=models.PROTECT, related_name="recoveries")
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[NON_NEGATIVE])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["advance", "payroll_record"], name="unique_advance_payroll_recovery"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="positive_advance_recovery"),
        ]


class OneTimePayment(models.Model):
    reimbursement = models.OneToOneField(Reimbursement, on_delete=models.PROTECT, related_name="payment")
    payroll_record = models.ForeignKey(PayrollRecord, on_delete=models.PROTECT)
