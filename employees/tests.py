from datetime import date
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from .models import Employee


class EmployeeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.employee = Employee.objects.create(
            employee_id="EMP-001",
            name="Anisha Shrestha",
            department="Finance",
            designation="Accountant",
            employment_type=Employee.EmploymentType.SSF,
            basic_salary=Decimal("62000.75"),
            joining_date=date(2025, 1, 10),
            bank_name="Demo Bank",
            bank_account_number="000123",
        )
        cls.other_employee = Employee.objects.create(
            employee_id="EMP-002",
            name="Rekha Tamang",
            department="Finance",
            designation="Analyst",
            employment_type=Employee.EmploymentType.NON_SSF,
            basic_salary=Decimal("57000.00"),
            joining_date=date(2025, 2, 10),
            is_active=False,
        )

    def setUp(self):
        staff = get_user_model().objects.create_user("employee-test-staff", is_staff=True)
        self.client.force_login(staff)

    def employee_data(self, **changes):
        data = {
            "employee_id": "EMP-003",
            "name": "Suman Thapa",
            "department": "Engineering",
            "designation": "Developer",
            "employment_type": Employee.EmploymentType.SSF,
            "basic_salary": "95000.25",
            "joining_date": "2025-03-10",
            "bank_name": "Demo Bank",
            "bank_account_number": "000456",
            "is_active": "on",
        }
        data.update(changes)
        return data

    def test_model_saves_decimal_salary_and_account_number(self):
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.basic_salary, Decimal("62000.75"))
        self.assertEqual(self.employee.bank_account_number, "000123")
        self.assertTrue(self.employee.is_active)
        self.assertEqual(str(self.employee), "EMP-001 - Anisha Shrestha")

    def test_employee_id_is_unique_in_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Employee.objects.create(**self.employee_data(employee_id="EMP-001", is_active=True))

    def test_list_and_detail_pages(self):
        listing = self.client.get(reverse("employees:list"))
        self.assertContains(listing, self.employee.name)
        self.assertContains(listing, self.other_employee.name)
        detail = self.client.get(self.employee.get_absolute_url())
        self.assertContains(detail, self.employee.name)
        self.assertContains(detail, "000123")

    def test_search_and_filter_together(self):
        url = reverse("employees:list")
        searched = self.client.get(url, {"q": "  anisha  "})
        self.assertQuerySetEqual(searched.context["employees"], [self.employee])
        for employee in (self.employee, self.other_employee):
            with self.subTest(employment_type=employee.employment_type):
                filtered = self.client.get(
                    url, {"q": "finance", "employment_type": employee.employment_type}
                )
                self.assertQuerySetEqual(filtered.context["employees"], [employee])

    def test_add_employee(self):
        url = reverse("employees:add")
        self.assertTemplateUsed(self.client.get(url), "employees/employee_form.html")
        response = self.client.post(url, self.employee_data())
        employee = Employee.objects.get(employee_id="EMP-003")
        self.assertRedirects(response, employee.get_absolute_url())
        self.assertEqual(employee.basic_salary, Decimal("95000.25"))

    def test_add_rejects_duplicate_id_and_negative_salary(self):
        response = self.client.post(
            reverse("employees:add"),
            self.employee_data(employee_id="EMP-001", basic_salary="-1"),
        )
        self.assertIn("employee_id", response.context["form"].errors)
        self.assertIn("basic_salary", response.context["form"].errors)
        self.assertEqual(Employee.objects.count(), 2)

    def test_edit_employee(self):
        url = reverse("employees:edit", args=[self.employee.pk])
        form_page = self.client.get(url)
        self.assertContains(form_page, 'value="2025-01-10"')
        data = self.employee_data(employee_id=self.employee.employee_id, name="Anisha Rai")
        del data["is_active"]
        response = self.client.post(url, data)
        self.assertRedirects(response, self.employee.get_absolute_url())
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.name, "Anisha Rai")
        self.assertFalse(self.employee.is_active)

    def test_delete_requires_confirmation_post(self):
        url = reverse("employees:delete", args=[self.employee.pk])
        self.assertContains(self.client.get(url), "Permanently delete")
        self.assertEqual(self.client.delete(url).status_code, 405)
        self.assertTrue(Employee.objects.filter(pk=self.employee.pk).exists())
        self.assertRedirects(self.client.post(url), reverse("employees:list"))
        self.assertFalse(Employee.objects.filter(pk=self.employee.pk).exists())
        self.assertEqual(self.client.get(self.employee.get_absolute_url()).status_code, 404)

    def test_dashboard_counts_come_from_database(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.context["counts"], {"total": 2, "active": 1, "ssf": 1, "non_ssf": 1})
        self.assertContains(response, "Total employees")

    def test_seed_demo_is_idempotent_and_preserves_edits(self):
        output = StringIO()
        call_command("seed_demo", stdout=output)
        Employee.objects.filter(employee_id="DEMO-001").update(name="Edited demo name")
        call_command("seed_demo", stdout=output)
        demo = Employee.objects.filter(employee_id__startswith="DEMO-")
        self.assertEqual(demo.count(), 6)
        self.assertEqual(demo.get(employee_id="DEMO-001").name, "Edited demo name")
        self.assertIn("Created 0 demo employee(s).", output.getvalue())
