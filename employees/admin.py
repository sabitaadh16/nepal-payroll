from django.contrib import admin

from .models import Employee


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("employee_id", "name", "department", "employment_type", "is_active")
    list_filter = ("employment_type", "department", "is_active")
    search_fields = ("employee_id", "name", "department", "designation")
