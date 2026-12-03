from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse


class Employee(models.Model):
    class EmploymentType(models.TextChoices):
        SSF = "SSF", "SSF"
        NON_SSF = "NON_SSF", "Non-SSF"

    employee_id = models.CharField("employee ID", max_length=30, unique=True)
    name = models.CharField(max_length=120)
    department = models.CharField(max_length=100)
    designation = models.CharField(max_length=100)
    employment_type = models.CharField(max_length=7, choices=EmploymentType.choices)
    basic_salary = models.DecimalField(
        "basic salary (NPR)", max_digits=12, decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    joining_date = models.DateField()
    bank_name = models.CharField(max_length=120, blank=True)
    bank_account_number = models.CharField(max_length=40, blank=True)
    is_active = models.BooleanField("active", default=True)

    class Meta:
        ordering = ["employee_id"]

    def __str__(self):
        return f"{self.employee_id} - {self.name}"

    def get_absolute_url(self):
        return reverse("employees:detail", args=[self.pk])
