from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from employees.models import Employee
from payroll.demo import seed_payroll_demo


class Command(BaseCommand):
    help = "Create fictional employees and example payroll settings and records."

    @transaction.atomic
    def handle(self, *args, **options):
        ssf = Employee.EmploymentType.SSF
        non_ssf = Employee.EmploymentType.NON_SSF
        demo_employees = [
            ("Anisha Shrestha", "Finance", "Accountant", ssf, "62000.00", True),
            ("Suman Thapa", "Engineering", "Developer", ssf, "95000.00", True),
            ("Prakriti Rai", "Operations", "Coordinator", non_ssf, "48000.00", True),
            ("Nirajan Gurung", "Engineering", "QA Analyst", ssf, "68000.00", True),
            ("Rekha Tamang", "Finance", "Analyst", non_ssf, "57000.00", True),
            ("Bibek Karki", "Operations", "Associate", non_ssf, "42000.00", False),
        ]

        employees = []
        created_count = 0
        for number, employee in enumerate(demo_employees, start=1):
            name, department, designation, employment_type, salary, is_active = employee
            employee, created = Employee.objects.get_or_create(
                employee_id=f"DEMO-{number:03d}",
                defaults={
                    "name": name,
                    "department": department,
                    "designation": designation,
                    "employment_type": employment_type,
                    "basic_salary": Decimal(salary),
                    "joining_date": date(2025, number, 10),
                    "bank_name": "Demo Bank",
                    "bank_account_number": f"DEMO-ACCOUNT-{number:03d}",
                    "is_active": is_active,
                },
            )
            employees.append(employee)
            created_count += int(created)

        seed_payroll_demo(employees)

        self.stdout.write(self.style.SUCCESS(f"Created {created_count} demo employee(s)."))
