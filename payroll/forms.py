from django import forms
from django.utils import timezone

from employees.models import Employee

from .models import Advance, FiscalYear


def current_month():
    return timezone.localdate().replace(day=1)


class PayMonthField(forms.DateField):
    def __init__(self):
        super().__init__(
            label="Pay month", input_formats=["%Y-%m"], initial=current_month,
            widget=forms.DateInput(format="%Y-%m", attrs={"type": "month"}),
        )


class PayrollPreviewForm(forms.Form):
    employee = forms.ModelChoiceField(queryset=Employee.objects.filter(is_active=True))
    month = PayMonthField()


class PayrollRunForm(forms.Form):
    month = PayMonthField()
    fiscal_year = forms.ModelChoiceField(queryset=FiscalYear.objects.all())
    employment_type = forms.ChoiceField(
        required=False, choices=[("", "All employees"), *Employee.EmploymentType.choices]
    )


class AdvanceForm(forms.ModelForm):
    class Meta:
        model = Advance
        fields = ["employee", "original_amount", "issue_date", "monthly_recovery"]
        widgets = {"issue_date": forms.DateInput(attrs={"type": "date"})}
