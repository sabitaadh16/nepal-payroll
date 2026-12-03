from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.access import owned_employee, staff_required

from .forms import AdvanceForm, PayrollPreviewForm, PayrollRunForm
from .models import Advance, EmployeeAllowance, FiscalYear, Overtime, PayrollRecord, PayrollRun, Reimbursement
from .processing import create_draft, eligible_employees, finalize_run, prepare_payroll, preview_run
from .services import PayrollConfigurationError


@staff_required
def allowances(request):
    assignments = EmployeeAllowance.objects.select_related("employee", "allowance")
    return render(request, "payroll/allowances.html", {"assignments": assignments})


@staff_required
def overtime(request):
    records = Overtime.objects.select_related("employee")
    return render(request, "payroll/overtime.html", {"records": records})


@staff_required
def settings(request):
    fiscal_years = FiscalYear.objects.prefetch_related("tax_slabs")
    return render(request, "payroll/settings.html", {"fiscal_years": fiscal_years})


@staff_required
def preview(request):
    form = PayrollPreviewForm(request.GET or None)
    context = {"form": form}
    if form.is_valid():
        employee = form.cleaned_data["employee"]
        month = form.cleaned_data["month"]
        try:
            if not eligible_employees(month).filter(pk=employee.pk).exists():
                raise PayrollConfigurationError("This employee is not eligible for the selected month.")
            result, _, secret_salary = prepare_payroll(employee, month)
        except PayrollConfigurationError as exc:
            form.add_error("month", str(exc))
        else:
            context.update(employee=employee, month=month, result=result, secret_salary=secret_salary)
    return render(request, "payroll/preview.html", context)


@staff_required
def advances(request):
    form = AdvanceForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        form.save()
        messages.success(request, "Salary advance issued.")
        return redirect("payroll:advances")

    advances = Advance.objects.select_related("employee").annotate(
        balance=F("original_amount") - Sum("recoveries__amount", default=0)
    ).prefetch_related("recoveries__payroll_record")
    return render(request, "payroll/advances.html", {"form": form, "advances": advances})


@staff_required
def reimbursements(request):
    records = Reimbursement.objects.select_related("employee")
    return render(request, "payroll/reimbursements.html", {"records": records})


@staff_required
def runs(request):
    form = PayrollRunForm(request.POST if request.method == "POST" else None)
    context = {"form": form, "runs": PayrollRun.objects.select_related("fiscal_year")}
    if form.is_valid():
        try:
            if request.POST.get("action") == "draft":
                run = create_draft(**form.cleaned_data)
                return redirect("payroll:run_detail", pk=run.pk)
            context["preview"] = preview_run(**form.cleaned_data)
            context["month"] = form.cleaned_data["month"]
        except PayrollConfigurationError as exc:
            form.add_error(None, str(exc))
    return render(request, "payroll/runs.html", context)


@staff_required
def run_detail(request, pk):
    run = get_object_or_404(PayrollRun.objects.select_related("fiscal_year"), pk=pk)
    return render(request, "payroll/run_detail.html", {"run": run})


@staff_required
@require_POST
def finalize(request, pk):
    get_object_or_404(PayrollRun, pk=pk)
    try:
        if finalize_run(pk):
            messages.success(request, "Payroll finalized.")
        else:
            messages.info(request, "Payroll was already finalized.")
    except PayrollConfigurationError as exc:
        messages.error(request, str(exc))
    return redirect("payroll:run_detail", pk=pk)


@staff_required
@require_POST
def discard(request, pk):
    with transaction.atomic():
        # Claim a draft with a write so discarding and finalization cannot race.
        draft = PayrollRun.objects.filter(pk=pk, status=PayrollRun.Status.DRAFT)
        if draft.update(status=PayrollRun.Status.DRAFT):
            draft.delete()
            messages.success(request, "Draft discarded.")
    return redirect("payroll:runs")


@staff_required
def internal_record(request, pk):
    record = get_object_or_404(PayrollRecord.objects.select_related("run"), pk=pk)
    return render(request, "payroll/record.html", {"record": record, "internal": True})


def employee_records(user):
    employee = owned_employee(user)
    return PayrollRecord.objects.filter(employee=employee, run__status=PayrollRun.Status.FINALIZED)


@login_required
def my_payroll(request):
    records = employee_records(request.user).order_by("-month").values("pk", "month", "gross", "net")
    return render(request, "payroll/my_payroll.html", {"records": records})


@login_required
def my_record(request, pk):
    records = employee_records(request.user).values(
        "month", "employee_snapshot", "earnings", "deductions", "gross", "net"
    )
    record = get_object_or_404(records, pk=pk)
    return render(request, "payroll/record.html", {"record": record})
