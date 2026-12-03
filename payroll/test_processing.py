from datetime import date
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from employees.models import Employee

from .models import Advance, AdvanceRecovery, EmployeeAccess, FiscalYear, OneTimePayment, PayrollRecord, PayrollRun, Reimbursement, SecretSalary
from .processing import create_draft, eligible_employees, finalize_run, prepare_payroll
from .services import PayrollConfigurationError


DECEMBER = date(2026, 12, 1)
JANUARY = date(2027, 1, 1)


class PayrollProcessingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.year = FiscalYear.objects.create(
            name="2083/84", start_month=date(2026, 8, 1), end_month=date(2027, 7, 1)
        )
        cls.year.tax_slabs.create(position=1, upper_limit=1000000, rate=1)
        cls.year.tax_slabs.create(position=2, rate=10)
        cls.employee = cls.make_employee("P-001", Employee.EmploymentType.SSF)
        cls.staff = get_user_model().objects.create_user("staff", is_staff=True)
        cls.user = get_user_model().objects.create_user("employee", password="Local-test-123")
        EmployeeAccess.objects.create(user=cls.user, employee=cls.employee)

    @staticmethod
    def make_employee(employee_id, employment_type, **overrides):
        values = {
            "employee_id": employee_id, "name": employee_id, "department": "Finance",
            "designation": "Analyst", "employment_type": employment_type,
            "basic_salary": Decimal("10000"), "joining_date": date(2025, 1, 1),
        }
        values.update(overrides)
        return Employee.objects.create(**values)

    def advance(self, amount, monthly, issue_date=date(2026, 11, 1)):
        return Advance.objects.create(
            employee=self.employee, original_amount=amount, monthly_recovery=monthly, issue_date=issue_date
        )

    def reimbursement(self, kind, **overrides):
        values = {
            "employee": self.employee, "description": "Travel expenses",
            "kind": kind, "effective_month": DECEMBER, "amount": Decimal("500"),
        }
        values.update(overrides)
        return Reimbursement.objects.create(**values)

    def test_one_time_reimbursement_only_in_effective_month_and_outside_tax(self):
        self.reimbursement(Reimbursement.Type.ONE_TIME)
        for month, gross in [(date(2026, 11, 1), "10000"), (DECEMBER, "10500"), (JANUARY, "10000")]:
            with self.subTest(month=month):
                result, _, _ = prepare_payroll(self.employee, month)
                self.assertEqual(result.gross, Decimal(gross))
                self.assertEqual(result.monthly_taxable, Decimal("8900"))
                self.assertEqual(result.monthly_tds, Decimal("0"))

    def test_one_time_payment_is_committed_once_and_bound_to_the_reimbursement(self):
        item = self.reimbursement(Reimbursement.Type.ONE_TIME)
        run = create_draft(DECEMBER, self.year)
        self.assertFalse(OneTimePayment.objects.exists())
        self.assertTrue(finalize_run(run.pk))
        record = run.records.get()
        self.assertEqual(record.gross, Decimal("10500"))
        self.assertEqual(record.net, Decimal("9200"))
        self.assertFalse(finalize_run(run.pk))
        self.assertEqual(OneTimePayment.objects.get().reimbursement, item)
        with self.assertRaises(IntegrityError), transaction.atomic():
            OneTimePayment.objects.create(reimbursement=item, payroll_record=record)
        self.assertEqual(prepare_payroll(self.employee, DECEMBER)[0].gross, Decimal("10000"))

    def test_recurring_reimbursement_stops_without_rewriting_finalized_months(self):
        item = self.reimbursement(Reimbursement.Type.RECURRING)
        december = create_draft(DECEMBER, self.year)
        finalize_run(december.pk)
        january = create_draft(JANUARY, self.year)
        finalize_run(january.pk)
        for run in (december, january):
            self.assertEqual(run.records.get().gross, Decimal("10500"))
        item.end_month = JANUARY
        item.save()
        self.assertEqual(prepare_payroll(self.employee, date(2027, 2, 1))[0].gross, Decimal("10000"))
        item.is_active = False
        item.save()
        self.assertEqual(prepare_payroll(self.employee, JANUARY)[0].gross, Decimal("10000"))
        self.assertEqual(january.records.get().gross, Decimal("10500"))

    def test_finalize_revalidates_reimbursement_since_draft(self):
        item = self.reimbursement(Reimbursement.Type.ONE_TIME)
        run = create_draft(DECEMBER, self.year)
        self.assertEqual(run.records.get().gross, Decimal("10500"))
        item.is_active = False
        item.save()
        finalize_run(run.pk)
        self.assertEqual(run.records.get().gross, Decimal("10000"))
        self.assertFalse(OneTimePayment.objects.exists())

    def test_partial_then_full_recovery_never_changes_balance_in_draft(self):
        advance = self.advance("2000", "1500")
        self.assertEqual(prepare_payroll(self.employee, DECEMBER)[0].net, Decimal("8700"))
        december = create_draft(DECEMBER, self.year)
        self.assertEqual(advance.outstanding_balance, Decimal("2000"))
        self.assertEqual(december.records.get().advance_recovery, Decimal("0"))
        finalize_run(december.pk)
        self.assertEqual(advance.outstanding_balance, Decimal("500"))
        self.assertEqual(december.records.get().net, Decimal("7200"))
        january = create_draft(JANUARY, self.year)
        finalize_run(january.pk)
        self.assertEqual(advance.outstanding_balance, Decimal("0"))
        self.assertEqual(january.records.get().advance_recovery, Decimal("500"))
        self.assertEqual(january.records.get().net, Decimal("8200"))
        self.assertFalse(finalize_run(january.pk))
        self.assertEqual(AdvanceRecovery.objects.count(), 2)

    def test_fifo_and_available_pay_cap_with_multiple_advances(self):
        later = self.advance("10000", "7500", date(2026, 11, 5))
        earlier = self.advance("10000", "6000", date(2026, 11, 2))
        future = self.advance("10000", "6000", JANUARY)
        run = create_draft(DECEMBER, self.year)
        finalize_run(run.pk)
        self.assertEqual(earlier.outstanding_balance, Decimal("4000"))
        self.assertEqual(later.outstanding_balance, Decimal("7300"))
        self.assertEqual(future.outstanding_balance, Decimal("10000"))
        self.assertEqual(run.records.get().advance_recovery, Decimal("8700"))
        self.assertEqual(run.records.get().net, Decimal("0"))

    def test_finalization_revalidates_advance_balance(self):
        advance = self.advance("2000", "1500")
        december = create_draft(DECEMBER, self.year)
        january = create_draft(JANUARY, self.year)
        finalize_run(december.pk)
        finalize_run(january.pk)
        self.assertEqual(advance.outstanding_balance, Decimal("0"))
        self.assertEqual(january.records.get().advance_recovery, Decimal("500"))

    def test_finalization_rolls_back_prior_employee_writes(self):
        advance = self.advance("2000", "1500")
        self.reimbursement(Reimbursement.Type.ONE_TIME)
        self.make_employee("P-002", Employee.EmploymentType.NON_SSF)
        run = create_draft(DECEMBER, self.year)
        with patch("payroll.processing.prepare_payroll", side_effect=[
            prepare_payroll(self.employee, DECEMBER), PayrollConfigurationError("Invalid payroll")
        ]):
            with self.assertRaisesMessage(PayrollConfigurationError, "Invalid payroll"):
                finalize_run(run.pk)
        run.refresh_from_db()
        self.assertEqual(run.status, PayrollRun.Status.DRAFT)
        self.assertIsNone(run.finalized_at)
        self.assertFalse(OneTimePayment.objects.exists())
        self.assertEqual(advance.outstanding_balance, Decimal("2000"))
        self.assertEqual(run.records.get(employee=self.employee).advance_recovery, Decimal("0"))

    def test_duplicate_records_are_rejected_by_service_and_database(self):
        run = create_draft(DECEMBER, self.year)
        with self.assertRaisesMessage(PayrollConfigurationError, "already has a payroll record"):
            create_draft(DECEMBER, self.year)
        duplicate = run.records.get()
        duplicate.pk = None
        with self.assertRaises(IntegrityError), transaction.atomic():
            duplicate.save(force_insert=True)
        self.assertEqual(PayrollRecord.objects.count(), 1)
        self.assertEqual(PayrollRun.objects.count(), 1)

    def test_filters_exclude_inactive_and_future_joiners_but_include_end_of_month(self):
        non_ssf = self.make_employee("P-002", Employee.EmploymentType.NON_SSF, joining_date=date(2026, 12, 31))
        self.make_employee("P-003", Employee.EmploymentType.SSF, is_active=False)
        self.make_employee("P-004", Employee.EmploymentType.NON_SSF, joining_date=JANUARY)
        self.assertCountEqual(eligible_employees(DECEMBER), [self.employee, non_ssf])
        ssf_run = create_draft(DECEMBER, self.year, Employee.EmploymentType.SSF)
        non_ssf_run = create_draft(DECEMBER, self.year, Employee.EmploymentType.NON_SSF)
        self.assertEqual(ssf_run.records.get().employee, self.employee)
        self.assertEqual(non_ssf_run.records.get().employee, non_ssf)
        self.assertEqual(non_ssf_run.records.get().gross, Decimal("10000"))
        self.assertEqual(non_ssf_run.records.get().net, Decimal("9700"))

    def test_secret_salary_only_changes_employer_cost(self):
        before, _, _ = prepare_payroll(self.employee, DECEMBER)
        SecretSalary.objects.create(
            employee=self.employee, description="Retention", amount=Decimal("4321.23"), effective_month=DECEMBER
        )
        after, _, _ = prepare_payroll(self.employee, DECEMBER)
        for field in ("earnings", "deductions", "gross", "net", "monthly_tds", "employee_ssf", "employer_ssf"):
            self.assertEqual(getattr(before, field), getattr(after, field))
        self.assertEqual(after.employer_cost, Decimal("16321.23"))

    def test_employee_portal_requires_ownership_and_excludes_internal_fields(self):
        SecretSalary.objects.create(
            employee=self.employee, description="Retention", amount=Decimal("4321.23"), effective_month=DECEMBER
        )
        other = self.make_employee("P-002", Employee.EmploymentType.NON_SSF)
        run = create_draft(DECEMBER, self.year)
        record = run.records.get(employee=self.employee)
        other_record = run.records.get(employee=other)
        url = reverse("payroll:my_record", args=[record.pk])
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 404)
        finalize_run(run.pk)
        response = self.client.get(url)
        self.assertContains(response, "8,700.00")
        for text in ("Secret salary", "4,321.23", "16,321.23", "Internal employer cost"):
            self.assertNotContains(response, text)
        self.assertEqual(self.client.get(reverse("payroll:my_record", args=[other_record.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("payroll:internal_record", args=[record.pk])).status_code, 403)
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("payroll:internal_record", args=[record.pk])), "4,321.23")

    def test_anonymous_and_employee_cannot_access_management_routes(self):
        routes = [
            reverse("employees:list"), reverse("payroll:allowances"), reverse("payroll:overtime"),
            reverse("payroll:settings"), reverse("payroll:preview"), reverse("payroll:runs"),
            reverse("payroll:advances"), reverse("payroll:reimbursements"),
            reverse("payroll:finalize", args=[1]), reverse("payroll:discard", args=[1]),
        ]
        for url in routes:
            self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.user)
        for url in routes:
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(reverse("payroll:finalize", args=[1])).status_code, 403)
        admin_url = reverse("admin:payroll_secretsalary_changelist")
        self.assertRedirects(self.client.get(admin_url), f"/admin/login/?next={admin_url}")
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("payroll:my_payroll"))

    def test_login_logout_and_staff_management_workflow(self):
        response = self.client.post(reverse("login"), {"username": "employee", "password": "Local-test-123"})
        self.assertRedirects(response, reverse("dashboard"), fetch_redirect_response=False)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))
        self.client.force_login(self.staff)
        url = reverse("payroll:advances")
        invalid = self.client.post(url, {
            "employee": self.employee.pk, "original_amount": "-100", "monthly_recovery": "50",
            "issue_date": "2026-11-01",
        })
        self.assertIn("original_amount", invalid.context["form"].errors)
        self.assertFalse(Advance.objects.exists())
        self.assertRedirects(self.client.post(url, {
            "employee": self.employee.pk, "original_amount": "100", "monthly_recovery": "50",
            "issue_date": "2026-11-01",
        }), url)
        data = {"month": "2026-12", "fiscal_year": self.year.pk, "employment_type": ""}
        runs_url = reverse("payroll:runs")
        self.assertContains(self.client.post(runs_url, {**data, "action": "preview"}), "8,700.00")
        self.assertFalse(PayrollRun.objects.exists())
        response = self.client.post(runs_url, {**data, "action": "draft"})
        run = PayrollRun.objects.get()
        detail = reverse("payroll:run_detail", args=[run.pk])
        self.assertRedirects(response, detail)
        finalize_url = reverse("payroll:finalize", args=[run.pk])
        self.assertEqual(self.client.get(finalize_url).status_code, 405)
        self.assertRedirects(self.client.post(finalize_url), detail)
        self.assertContains(self.client.get(reverse("dashboard")), "8,650.00")
        self.assertContains(self.client.get(url), "Pending")

    def test_finalized_snapshot_survives_employee_and_settings_edits(self):
        run = create_draft(DECEMBER, self.year)
        finalize_run(run.pk)
        original = run.records.values().get()
        Employee.objects.filter(pk=self.employee.pk).update(name="New name", basic_salary=99999)
        FiscalYear.objects.filter(pk=self.year.pk).update(employee_ssf_rate=30)
        self.year.tax_slabs.update(rate=42)
        self.assertEqual(run.records.values().get(), original)
        self.assertEqual(original["configuration"]["employee_ssf_rate"], "11.00")
        self.assertEqual(original["employee_snapshot"]["basic_salary"], "10000.00")
        self.assertEqual(original["net"], Decimal("8700"))

    def test_invalid_mandatory_deductions_prevent_draft(self):
        self.year.security_fund_rate = Decimal("100")
        self.year.save()
        with self.assertRaisesMessage(PayrollConfigurationError, "Mandatory deductions exceed"):
            create_draft(DECEMBER, self.year)
        self.assertFalse(PayrollRun.objects.exists())

    def test_seed_demo_is_idempotent_and_preserves_finalized_payroll(self):
        call_command("seed_demo", stdout=StringIO())
        month = DECEMBER
        draft = create_draft(month, self.year)
        finalize_run(draft.pk)
        snapshots = list(draft.records.values())
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(Employee.objects.filter(employee_id__startswith="DEMO-").count(), 6)
        self.assertEqual(Advance.objects.count(), 2)
        self.assertEqual(Reimbursement.objects.count(), 3)
        self.assertEqual(SecretSalary.objects.count(), 2)
        self.assertEqual(EmployeeAccess.objects.count(), 3)
        self.assertEqual(list(draft.records.values()), snapshots)


    def test_earlier_finalization_is_refused_after_later_payroll_for_same_employee(self):
        advance = self.advance("2000", "1500")
        item = self.reimbursement(Reimbursement.Type.ONE_TIME)
        earlier = create_draft(DECEMBER, self.year)
        later = create_draft(JANUARY, self.year)
        finalize_run(later.pk)
        with self.assertRaisesMessage(PayrollConfigurationError, "Payroll must finalize in month order"):
            finalize_run(earlier.pk)
        earlier.refresh_from_db()
        self.assertEqual(earlier.status, PayrollRun.Status.DRAFT)
        self.assertEqual(advance.outstanding_balance, Decimal("500"))
        self.assertFalse(OneTimePayment.objects.filter(reimbursement=item).exists())

    def test_financial_admin_records_are_read_only_and_finalize_requires_csrf(self):
        from django.test import Client

        run = create_draft(DECEMBER, self.year)
        finalize_run(run.pk)
        staff = get_user_model().objects.create_superuser("audit-admin", password="dummy-pass")
        client = Client(enforce_csrf_checks=True)
        client.force_login(staff)
        url = reverse("payroll:finalize", args=[run.pk])
        self.assertEqual(client.post(url).status_code, 403)
        self.client.force_login(staff)
        for model, pk in (("payrollrun", run.pk), ("payrollrecord", run.records.get().pk)):
            self.assertEqual(self.client.post(reverse(f"admin:payroll_{model}_change", args=[pk])).status_code, 403)
            self.assertEqual(self.client.post(reverse(f"admin:payroll_{model}_delete", args=[pk])).status_code, 403)
