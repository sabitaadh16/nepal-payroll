from decimal import Decimal

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.dateparse import parse_date

from .models import PayrollRecord, PayrollRun


def finalized_payslips():
    return PayrollRecord.objects.filter(run__status=PayrollRun.Status.FINALIZED)


def payslip_context(record, *, standalone=False):
    """Build the same allowlisted context for the web page and offline exports."""
    snapshot = record.employee_snapshot
    account = snapshot.get("bank_account_number", "").strip()
    masked_account = ""
    if account:
        masked_account = "••••"
        if len(account) > 4:
            masked_account += f" {account[-4:]}"

    earnings = [{"label": line["label"], "amount": line["amount"]} for line in record.earnings]
    deductions = [{"label": line["label"], "amount": line["amount"]} for line in record.deductions]
    if not record.advance_recovery:
        deductions.append({"label": "Advance recovery", "amount": Decimal("0.00")})

    return {
        "standalone": standalone,
        "company_name": "Himalayan Meridian Services",
        "company_address": "Lazimpat, Kathmandu 44600, Nepal",
        "month": record.month,
        "generated_date": timezone.localdate(),
        "employee": {
            "id": snapshot["employee_id"],
            "name": snapshot["name"],
            "department": snapshot["department"],
            "designation": snapshot["designation"],
            "employment_type": snapshot["employment_type"],
            "joining_date": parse_date(snapshot["joining_date"]),
            "bank_name": snapshot.get("bank_name", ""),
            "account": masked_account,
        },
        "earnings": earnings,
        "deductions": deductions,
        "gross": record.gross,
        "total_deductions": sum((Decimal(line["amount"]) for line in deductions), Decimal("0")),
        "net": record.net,
        "employer_ssf": record.employer_ssf if snapshot["employment_type"] == "SSF" else None,
    }


def render_standalone(record):
    context = payslip_context(record, standalone=True)
    context["stylesheet"] = (settings.BASE_DIR / "static/css/payslip.css").read_text(encoding="utf-8")
    return render_to_string("payroll/payslip.html", context)
