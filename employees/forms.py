from django import forms

from .models import Employee


class EmployeeForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = [
            "employee_id", "name", "department", "designation",
            "employment_type", "basic_salary", "joining_date",
            "bank_name", "bank_account_number", "is_active",
        ]
        widgets = {
            "joining_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }
        help_texts = {
            "bank_account_number": "Use a fictional account number for demo records.",
        }
