from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.shortcuts import redirect, render

from employees.models import Employee
from payroll.models import Advance, AdvanceRecovery, PayrollRecord, PayrollRun


@login_required
def dashboard(request):
    if not request.user.is_staff:
        return redirect("payroll:my_payroll")

    counts = Employee.objects.aggregate(
        total=Count("pk"),
        active=Count("pk", filter=Q(is_active=True)),
        ssf=Count("pk", filter=Q(employment_type=Employee.EmploymentType.SSF)),
        non_ssf=Count("pk", filter=Q(employment_type=Employee.EmploymentType.NON_SSF)),
    )
    finalized = PayrollRun.objects.filter(status=PayrollRun.Status.FINALIZED)
    latest_month = finalized.values_list("month", flat=True).first()
    totals = PayrollRecord.objects.filter(
        month=latest_month, run__status=PayrollRun.Status.FINALIZED
    ).aggregate(
        gross=Sum("gross", default=0), net=Sum("net", default=0),
        employer_ssf=Sum("employer_ssf", default=0), cost=Sum("employer_cost", default=0),
    )
    issued = Advance.objects.aggregate(total=Sum("original_amount", default=0))["total"]
    recovered = AdvanceRecovery.objects.aggregate(total=Sum("amount", default=0))["total"]
    return render(request, "core/dashboard.html", {
        "counts": counts, "totals": totals, "latest_month": latest_month,
        "outstanding": issued - recovered, "runs": PayrollRun.objects.select_related("fiscal_year")[:5],
    })
