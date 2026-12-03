from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from employees.models import Employee

from .models import EmployeeAccess, FiscalYear, PayrollRecord
from .processing import create_draft, finalize_run


class PayslipTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.month = date(2026, 12, 1)
        cls.year = FiscalYear.objects.get(name="2083/84")
        cls.payroll_run = create_draft(cls.month, cls.year)
        finalize_run(cls.payroll_run.pk)
        cls.ssf = cls.payroll_run.records.get(employee__employee_id="DEMO-001")
        cls.non_ssf = cls.payroll_run.records.get(employee__employee_id="DEMO-003")
        cls.staff = get_user_model().objects.get(username="demo-admin")
        cls.employee = get_user_model().objects.get(username="demo-employee-001")

    def detail(self, record):
        return reverse("payroll:payslip", args=[record.pk])

    def test_staff_can_open_finalized_payslips_from_run(self):
        self.client.force_login(self.staff)
        self.assertContains(
            self.client.get(reverse("payroll:run_detail", args=[self.payroll_run.pk])), self.detail(self.ssf)
        )
        response = self.client.get(self.detail(self.non_ssf))
        self.assertContains(response, "December 2026")
        self.assertContains(response, "Print / Save as PDF")

    def test_staff_can_search_snapshot_name_or_id_and_filter_period_and_type(self):
        self.client.force_login(self.staff)
        url = reverse("payroll:payslips")
        for query in ("anisha", "demo-001"):
            response = self.client.get(url, {"q": query, "month": "2026-12", "employment_type": "SSF"})
            self.assertContains(response, self.detail(self.ssf))
            self.assertNotContains(response, self.detail(self.non_ssf))
        response = self.client.get(url, {"month": "2026-12", "employment_type": "Non-SSF"})
        self.assertContains(response, self.detail(self.non_ssf))
        self.assertNotContains(response, self.detail(self.ssf))
        self.assertContains(self.client.get(url, {"month": "2027-01"}), "No finalized payslips found.")

    def test_employee_can_list_and_open_own_payslip_only(self):
        self.client.force_login(self.employee)
        response = self.client.get(reverse("payroll:payslips"))
        self.assertContains(response, self.detail(self.ssf))
        self.assertNotContains(response, self.detail(self.non_ssf))
        self.assertContains(self.client.get(self.detail(self.ssf)), "61,402.50")

    def test_employee_cannot_change_url_to_access_another_payslip(self):
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(self.detail(self.non_ssf)).status_code, 404)

    def test_unlinked_account_cannot_access_payslips(self):
        user = get_user_model().objects.create_user("unlinked")
        self.assertFalse(EmployeeAccess.objects.filter(user=user).exists())
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("payroll:payslips")).status_code, 404)

    def test_anonymous_access_redirects_to_login(self):
        for url in (reverse("payroll:payslips"), self.detail(self.ssf)):
            self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_draft_is_rejected_for_staff_and_owner(self):
        run = create_draft(date(2027, 1, 1), self.year, Employee.EmploymentType.SSF)
        draft = run.records.get(employee=self.ssf.employee)
        self.client.force_login(self.staff)
        self.assertNotContains(
            self.client.get(reverse("payroll:run_detail", args=[run.pk])), self.detail(draft)
        )
        self.assertEqual(self.client.get(self.detail(draft)).status_code, 404)
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(self.detail(draft)).status_code, 404)

    def test_payslip_excludes_internal_values_for_both_roles_and_masks_account(self):
        for user in (self.staff, self.employee):
            self.client.force_login(user)
            response = self.client.get(self.detail(self.ssf))
            for confidential in ("Secret salary", "5,500.00", "Internal employer cost", "92,362.50", "DEMO-ACCOUNT-001"):
                # 5,500.00 could become a legitimate amount if the fictional payroll changes.
                self.assertNotContains(response, confidential)
            self.assertContains(response, "•••• -001")
            self.assertIn("no-store", response["Cache-Control"])

    def test_itemized_totals_and_ssf_differences(self):
        self.client.force_login(self.staff)
        response = self.client.get(self.detail(self.ssf))
        for text in (
            "Basic salary", "Dearness", "Conveyance", "Transport Allowance", "Overtime",
            "One-time reimbursement: Client visit expenses", "Employee SSF", "Advance recovery",
            "Internal security fund", "74,462.50", "13,060.00", "61,402.50",
        ):
            self.assertContains(response, text)
        deductions, summary = response.content.decode().split('<div class="pay-summary">')
        self.assertNotIn("Employer SSF contribution", deductions)
        self.assertIn("Employer SSF contribution", summary)
        self.assertIn("12,400.00", summary)
        response = self.client.get(self.detail(self.non_ssf))
        self.assertNotContains(response, "Employee SSF")
        self.assertNotContains(response, "Employer SSF contribution")
        self.assertContains(response, "One-time reimbursement: Equipment expense")
        self.assertContains(response, "552.53")
        higher = self.payroll_run.records.get(employee__employee_id="DEMO-002")
        response = self.client.get(self.detail(higher))
        self.assertContains(response, "Recurring reimbursement: Internet expense")
        self.assertContains(response, "1,271.67")

    def test_historical_payslip_uses_snapshot_after_employee_and_rate_edits(self):
        Employee.objects.filter(pk=self.ssf.employee_id).update(
            name="Changed name", basic_salary=Decimal("123456.78"), bank_account_number="new-account"
        )
        FiscalYear.objects.filter(pk=self.year.pk).update(employer_ssf_rate=Decimal("25"))
        self.client.force_login(self.staff)
        response = self.client.get(self.detail(self.ssf))
        for text in ("Anisha Shrestha", "61,402.50", "12,400.00", "•••• -001"):
            self.assertContains(response, text)
        for text in ("Changed name", "123,456.78", "new-account"):
            self.assertNotContains(response, text)

    def test_sample_exports_have_standalone_styling_and_are_idempotent(self):
        expected = {
            "2026-12-demo-001-ssf.html": "61,402.50",
            "2026-12-demo-003-non-ssf.html": "53,090.60",
            "2026-12-demo-002-progressive-tax.html": "94,078.33",
        }
        with TemporaryDirectory() as folder:
            call_command("export_sample_payslips", output_dir=Path(folder), stdout=StringIO())
            files = {path.name: path for path in Path(folder).iterdir()}
            self.assertEqual(files.keys(), expected.keys())
            before = {}
            for name, path in files.items():
                html = path.read_text(encoding="utf-8")
                for text in (expected[name], "<style>", "@media print", "A4 portrait"):
                    self.assertIn(text, html)
                for text in ("Secret salary", "Internal employer cost", "92,362.50", "/static/", "Print / Save as PDF"):
                    self.assertNotIn(text, html)
                before[name] = (path.read_bytes(), path.stat().st_mtime_ns)
            call_command("export_sample_payslips", output_dir=Path(folder), stdout=StringIO())
            after = {name: (path.read_bytes(), path.stat().st_mtime_ns) for name, path in files.items()}
            self.assertEqual(before, after)
            self.assertEqual(PayrollRecord.objects.count(), 5)

    def test_export_fails_before_writing_if_required_records_are_missing(self):
        self.payroll_run.status = self.payroll_run.Status.DRAFT
        self.payroll_run.save(update_fields=["status"])
        with TemporaryDirectory() as folder:
            with self.assertRaisesMessage(CommandError, "Missing finalized December payroll"):
                call_command("export_sample_payslips", output_dir=Path(folder), stdout=StringIO())
            self.assertEqual(list(Path(folder).iterdir()), [])
