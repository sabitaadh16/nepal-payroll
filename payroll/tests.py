from datetime import date
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from employees.models import Employee

from .models import Allowance, EmployeeAllowance, FiscalYear, Overtime, TaxSlab
from .services import PayrollConfigurationError, annual_income_tax, calculate_payroll, round_money


MONTH = date(2026, 12, 1)
SLABS = [
    (Decimal("1000000"), Decimal("1")),
    (Decimal("1500000"), Decimal("10")),
    (Decimal("2500000"), Decimal("20")),
    (Decimal("4000000"), Decimal("27")),
    (None, Decimal("29")),
]


class TaxCalculationTests(SimpleTestCase):
    def test_progressive_tax_on_both_sides_of_every_boundary(self):
        cases = [
            ("0", "0"),
            ("999999", "9999.99"),
            ("1000000", "10000"),
            ("1000001", "10000.10"),
            ("1499999", "59999.90"),
            ("1500000", "60000"),
            ("1500001", "60000.20"),
            ("2499999", "259999.80"),
            ("2500000", "260000"),
            ("2500001", "260000.27"),
            ("3999999", "664999.73"),
            ("4000000", "665000"),
            ("4000001", "665000.29"),
            ("5000000", "955000"),
        ]
        for income, tax in cases:
            with self.subTest(income=income):
                self.assertEqual(annual_income_tax(Decimal(income), SLABS), Decimal(tax))

    def test_ssf_exempts_only_the_first_slab(self):
        for income, tax in [("999999", "0"), ("1000000", "0"), ("1000001", "0.10"), ("5000000", "945000")]:
            with self.subTest(income=income):
                self.assertEqual(
                    annual_income_tax(Decimal(income), SLABS, first_slab_exempt=True),
                    Decimal(tax),
                )

    def test_round_half_up_to_paisa(self):
        self.assertEqual(round_money(Decimal("1.005")), Decimal("1.01"))
        self.assertEqual(round_money(Decimal("1.004")), Decimal("1.00"))

    def test_invalid_tax_tables_are_rejected(self):
        invalid_tables = [
            [],
            SLABS[:-1],
            [SLABS[1], SLABS[0], SLABS[-1]],
            [SLABS[-1], SLABS[-1]],
            [(None, Decimal("101"))],
        ]
        for slabs in invalid_tables:
            with self.subTest(slabs=slabs), self.assertRaises(PayrollConfigurationError):
                annual_income_tax(Decimal("1"), slabs)


class PayrollTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.year = FiscalYear.objects.create(
            name="2083/84", start_month=date(2026, 8, 1), end_month=date(2027, 7, 1)
        )
        for position, (upper_limit, rate) in enumerate(SLABS, start=1):
            TaxSlab.objects.create(
                fiscal_year=cls.year, position=position, upper_limit=upper_limit, rate=rate
            )
        cls.employee = Employee.objects.create(
            employee_id="PAY-001", name="Anisha Rai", department="Finance",
            designation="Analyst", employment_type=Employee.EmploymentType.SSF,
            basic_salary=Decimal("100000"), joining_date=date(2025, 1, 1),
        )
        for name, amount in [("Dearness", "3000"), ("Conveyance", "2000"), ("Transport", "1250")]:
            EmployeeAllowance.objects.create(
                employee=cls.employee, allowance=Allowance.objects.create(name=name),
                amount=Decimal(amount),
            )
        Overtime.objects.create(
            employee=cls.employee, month=MONTH, hours=Decimal("2.50"), hourly_rate=Decimal("400.01")
        )

    def setUp(self):
        staff = get_user_model().objects.create_user("payroll-test-staff", is_staff=True)
        self.client.force_login(staff)

    def test_ssf_salary_breakdown(self):
        result = calculate_payroll(self.employee, MONTH)
        self.assertEqual(
            {line.label: line.amount for line in result.earnings},
            {
                "Basic salary": Decimal("100000.00"), "Dearness": Decimal("3000.00"),
                "Conveyance": Decimal("2000.00"), "Transport": Decimal("1250.00"),
                "Overtime": Decimal("1500.04"),
            },
        )
        self.assertEqual(
            {line.label: line.amount for line in result.deductions},
            {
                "Employee SSF": Decimal("11000.00"), "Income tax (TDS)": Decimal("1341.67"),
                "Internal security fund": Decimal("2000.00"),
            },
        )
        self.assertEqual(result.gross, Decimal("107750.04"))
        self.assertEqual(result.monthly_taxable, Decimal("96750.04"))
        self.assertEqual(result.annual_taxable, Decimal("1161000.48"))
        self.assertEqual(result.annual_tax, Decimal("16100.05"))
        self.assertEqual(result.total_deductions, Decimal("14341.67"))
        self.assertEqual(result.net, Decimal("93408.37"))
        self.assertEqual(result.employer_ssf, Decimal("20000.00"))
        self.assertEqual(result.employer_cost, Decimal("127750.04"))

    def test_non_ssf_salary_breakdown(self):
        self.employee.employment_type = Employee.EmploymentType.NON_SSF
        result = calculate_payroll(self.employee, MONTH)
        self.assertNotIn("Employee SSF", [line.label for line in result.deductions])
        self.assertEqual(result.employer_ssf, Decimal("0"))
        self.assertEqual(result.monthly_taxable, result.gross)
        self.assertEqual(result.monthly_tds, Decimal("3275.00"))
        self.assertEqual(result.net, Decimal("102475.04"))
        self.assertEqual(result.employer_cost, result.gross)

    def test_rates_and_tax_slabs_are_loaded_from_configuration(self):
        FiscalYear.objects.filter(pk=self.year.pk).update(
            employee_ssf_rate=10, employer_ssf_rate=15, security_fund_rate=3,
            overtime_multiplier=2,
        )
        self.year.tax_slabs.filter(position=2).update(rate=25)
        result = calculate_payroll(self.employee, MONTH)
        self.assertEqual(
            {line.label: line.amount for line in result.deductions},
            {
                "Employee SSF": Decimal("10000.00"), "Income tax (TDS)": Decimal("3729.18"),
                "Internal security fund": Decimal("3000.00"),
            },
        )
        self.assertEqual(result.employer_ssf, Decimal("15000.00"))
        self.assertEqual(result.gross, Decimal("108250.05"))

    def test_allowance_changes_and_overtime_month_selection(self):
        assignment = self.employee.allowances.get(allowance__name="Transport")
        assignment.allowance.name = "Travel"
        assignment.allowance.save()
        earlier = calculate_payroll(self.employee, date(2026, 11, 15))
        self.assertIn("Travel", [line.label for line in earlier.earnings])
        self.assertNotIn("Overtime", [line.label for line in earlier.earnings])
        assignment.delete()
        later = calculate_payroll(self.employee, MONTH)
        self.assertNotIn("Travel", [line.label for line in later.earnings])
        self.assertIn("Overtime", [line.label for line in later.earnings])

    def test_fiscal_year_is_selected_by_pay_period(self):
        following_year = FiscalYear.objects.create(
            name="2084/85", start_month=date(2027, 8, 1), end_month=date(2028, 7, 1),
            employer_ssf_rate=9,
        )
        following_year.tax_slabs.create(position=1, rate=0)
        self.assertEqual(calculate_payroll(self.employee, date(2027, 7, 31)).employer_ssf, Decimal("20000"))
        self.assertEqual(calculate_payroll(self.employee, date(2027, 8, 1)).employer_ssf, Decimal("9000"))

    def test_extension_inputs_keep_reimbursement_and_secret_salary_out_of_tax(self):
        normal = calculate_payroll(self.employee, MONTH)
        extended = calculate_payroll(
            self.employee, MONTH, reimbursements=Decimal("500.005"),
            advance_recovery=Decimal("110000"), secret_salary=Decimal("2500"),
        )
        self.assertEqual(extended.monthly_tds, normal.monthly_tds)
        self.assertEqual(extended.monthly_taxable, normal.monthly_taxable)
        self.assertEqual(extended.employer_ssf, normal.employer_ssf)
        self.assertEqual(extended.gross, normal.gross + Decimal("500.01"))
        self.assertEqual(extended.employer_cost, normal.employer_cost + Decimal("3000.01"))
        self.assertEqual(extended.deductions[-1].amount, normal.net + Decimal("500.01"))
        self.assertEqual(extended.net, Decimal("0.00"))
        self.assertEqual(len(extended.earnings), len(normal.earnings) + 1)

    def test_advance_smaller_than_available_pay(self):
        normal = calculate_payroll(self.employee, MONTH)
        result = calculate_payroll(self.employee, MONTH, advance_recovery=Decimal("550.005"))
        self.assertEqual(result.net, normal.net - Decimal("550.01"))
        self.assertEqual(result.employer_cost, normal.employer_cost)

    def test_preview_displays_selected_payroll_and_rejects_missing_configuration(self):
        url = reverse("payroll:preview")
        response = self.client.get(url, {"employee": self.employee.pk, "month": "2026-12"})
        self.assertContains(response, "93,408.37")
        self.assertContains(response, "127,750.04")
        self.assertContains(response, "Transport")
        self.assertContains(response, "Anisha Rai")
        response = self.client.get(url, {"employee": self.employee.pk, "month": "2025-12"})
        self.assertContains(response, "No payroll settings cover this pay month.")
        self.assertNotContains(response, "Net salary")
        response = self.client.get(url, {"employee": self.employee.pk, "month": "2026-99"})
        self.assertFormError(response.context["form"], "month", "Enter a valid date.")

    def test_payroll_navigation_and_management_pages(self):
        for name in ("allowances", "overtime", "preview", "settings"):
            with self.subTest(name=name):
                url = reverse(f"payroll:{name}")
                self.assertContains(self.client.get(reverse("dashboard")), f'href="{url}"')
                self.assertEqual(self.client.get(url).status_code, 200)

        admin = get_user_model().objects.create_superuser("test-admin", password="dummy-pass")
        self.client.force_login(admin)
        for model_name in ("allowance", "employeeallowance", "overtime", "fiscalyear", "taxslab"):
            with self.subTest(model=model_name):
                url = reverse(f"admin:payroll_{model_name}_changelist")
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_repeated_seed_preserves_payroll_rows_and_edits(self):
        # The seed creates slabs only when it creates the fiscal year.
        call_command("seed_demo", stdout=StringIO())
        self.year.tax_slabs.filter(position=1).update(rate=Decimal("1.25"))
        sample = Employee.objects.get(employee_id="DEMO-001")
        sample.allowances.filter(allowance__name="Dearness").update(amount=Decimal("4000"))
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(Employee.objects.filter(employee_id__startswith="DEMO-").count(), 6)
        self.assertEqual(FiscalYear.objects.count(), 1)
        self.assertEqual(TaxSlab.objects.count(), 5)
        self.assertEqual(Allowance.objects.count(), 4)
        self.assertEqual(EmployeeAllowance.objects.count(), 16)
        self.assertEqual(Overtime.objects.count(), 4)
        self.assertEqual(self.year.tax_slabs.get(position=1).rate, Decimal("1.25"))
        self.assertEqual(sample.allowances.get(allowance__name="Dearness").amount, Decimal("4000"))


    def test_admin_saves_valid_fiscal_year_and_rejects_incomplete_slabs(self):
        admin = get_user_model().objects.create_superuser("settings-admin", password="dummy-pass")
        self.client.force_login(admin)
        url = reverse("admin:payroll_fiscalyear_add")
        data = {
            "name": "2084/85",
            "start_month": "2027-08-01",
            "end_month": "2028-07-01",
            "employee_ssf_rate": "12",
            "employer_ssf_rate": "22",
            "security_fund_rate": "2.5",
            "overtime_multiplier": "1.75",
            "tax_slabs-TOTAL_FORMS": "1",
            "tax_slabs-INITIAL_FORMS": "0",
            "tax_slabs-0-position": "1",
            "tax_slabs-0-upper_limit": "1000000",
            "tax_slabs-0-rate": "2",
        }
        invalid = self.client.post(url, data)
        self.assertContains(invalid, "Tax slabs must end with an unlimited slab.")
        self.assertFalse(FiscalYear.objects.filter(name="2084/85").exists())
        data["tax_slabs-0-upper_limit"] = ""
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        year = FiscalYear.objects.get(name="2084/85")
        self.assertEqual(year.employee_ssf_rate, Decimal("12"))
        self.assertEqual(year.tax_slabs.get().rate, Decimal("2"))
