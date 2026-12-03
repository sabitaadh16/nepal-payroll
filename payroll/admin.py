from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet

from .models import (
    Advance, AdvanceRecovery, Allowance, EmployeeAccess, EmployeeAllowance, FiscalYear,
    OneTimePayment, Overtime, PayrollRecord, PayrollRun, Reimbursement, SecretSalary, TaxSlab,
)
from .services import PayrollConfigurationError, validate_tax_slabs


class TaxSlabFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        rows = sorted(
            (form.cleaned_data for form in self.forms if form.cleaned_data and not form.cleaned_data.get("DELETE")),
            key=lambda row: row["position"],
        )
        try:
            validate_tax_slabs([(row["upper_limit"], row["rate"]) for row in rows])
        except PayrollConfigurationError as exc:
            raise ValidationError(str(exc)) from exc


class TaxSlabInline(admin.TabularInline):
    model = TaxSlab
    formset = TaxSlabFormSet
    extra = 1


@admin.register(FiscalYear)
class FiscalYearAdmin(admin.ModelAdmin):
    list_display = ("name", "start_month", "end_month", "employee_ssf_rate", "employer_ssf_rate", "security_fund_rate", "overtime_multiplier")
    inlines = [TaxSlabInline]


@admin.register(TaxSlab)
class TaxSlabAdmin(admin.ModelAdmin):
    list_display = ("fiscal_year", "position", "upper_limit", "rate")
    list_filter = ("fiscal_year",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class EmployeeAllowanceInline(admin.TabularInline):
    model = EmployeeAllowance
    extra = 0
    autocomplete_fields = ["employee"]


@admin.register(Allowance)
class AllowanceAdmin(admin.ModelAdmin):
    search_fields = ("name",)
    inlines = [EmployeeAllowanceInline]


@admin.register(EmployeeAllowance)
class EmployeeAllowanceAdmin(admin.ModelAdmin):
    list_display = ("employee", "allowance", "amount")
    list_filter = ("allowance",)
    autocomplete_fields = ("employee", "allowance")


@admin.register(Overtime)
class OvertimeAdmin(admin.ModelAdmin):
    list_display = ("employee", "month", "hours", "hourly_rate")
    list_filter = ("month",)
    autocomplete_fields = ("employee",)


@admin.register(Reimbursement)
class ReimbursementAdmin(admin.ModelAdmin):
    list_display = ("employee", "description", "kind", "amount", "effective_month", "end_month", "is_active")
    list_filter = ("kind", "is_active")
    autocomplete_fields = ("employee",)

    def get_readonly_fields(self, request, obj=None):
        if obj and hasattr(obj, "payment"):
            return ("employee", "description", "kind", "amount", "effective_month", "end_month")
        return ()


@admin.register(SecretSalary)
class SecretSalaryAdmin(admin.ModelAdmin):
    list_display = ("employee", "description", "amount", "effective_month", "end_month", "is_active")
    list_filter = ("is_active",)
    autocomplete_fields = ("employee",)


@admin.register(EmployeeAccess)
class EmployeeAccessAdmin(admin.ModelAdmin):
    list_display = ("user", "employee")
    autocomplete_fields = ("employee",)


class PayrollHistoryAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Advance)
class AdvanceAdmin(PayrollHistoryAdmin):
    list_display = ("employee", "original_amount", "issue_date", "monthly_recovery", "outstanding_balance")


admin.site.register(
    [AdvanceRecovery, OneTimePayment, PayrollRecord, PayrollRun], PayrollHistoryAdmin
)
