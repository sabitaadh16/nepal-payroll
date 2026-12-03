from django import forms
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from core.access import owned_employee

from .forms import PayMonthField
from .payslips import finalized_payslips, payslip_context


class PayslipFilter(forms.Form):
    q = forms.CharField(label="Employee name or ID", required=False)
    month = PayMonthField()
    employment_type = forms.ChoiceField(required=False, choices=[
        ("", "All employment types"), ("SSF", "SSF"), ("Non-SSF", "Non-SSF"),
    ])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["month"].required = False
        self.fields["month"].initial = None


def visible_payslips(user):
    records = finalized_payslips()
    if not user.is_staff:
        records = records.filter(employee=owned_employee(user))
    return records


@login_required
def payslips(request):
    records = visible_payslips(request.user)
    form = PayslipFilter(request.GET or None) if request.user.is_staff else None
    if form and form.is_valid():
        query = form.cleaned_data["q"]
        month = form.cleaned_data["month"]
        employment_type = form.cleaned_data["employment_type"]
        if query:
            records = records.filter(
                Q(employee_snapshot__name__icontains=query) | Q(employee_snapshot__employee_id__icontains=query)
            )
        if month:
            records = records.filter(month=month)
        if employment_type:
            records = records.filter(employee_snapshot__employment_type=employment_type)
    rows = records.order_by("-month", "employee_snapshot__employee_id").values(
        "pk", "month", "employee_snapshot__employee_id", "employee_snapshot__name",
        "employee_snapshot__employment_type", "net",
    )
    return render(request, "payroll/payslips.html", {"rows": rows, "form": form})


@login_required
def payslip(request, pk):
    record = get_object_or_404(visible_payslips(request.user), pk=pk)
    response = render(request, "payroll/payslip.html", payslip_context(record))
    response["Cache-Control"] = "private, no-store"
    return response
