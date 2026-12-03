from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from .forms import EmployeeForm
from .models import Employee


class EmployeeListView(ListView):
    model = Employee
    context_object_name = "employees"

    def get_queryset(self):
        employees = super().get_queryset()
        query = self.request.GET.get("q", "").strip()
        employment_type = self.request.GET.get("employment_type", "")

        if query:
            employees = employees.filter(
                Q(employee_id__icontains=query)
                | Q(name__icontains=query)
                | Q(department__icontains=query)
                | Q(designation__icontains=query)
            )
        if employment_type in Employee.EmploymentType.values:
            employees = employees.filter(employment_type=employment_type)
        return employees

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["query"] = self.request.GET.get("q", "").strip()
        context["selected_type"] = self.request.GET.get("employment_type", "")
        context["employment_types"] = Employee.EmploymentType.choices
        return context


class EmployeeDetailView(DetailView):
    model = Employee


class EmployeeCreateView(CreateView):
    model = Employee
    form_class = EmployeeForm


class EmployeeUpdateView(UpdateView):
    model = Employee
    form_class = EmployeeForm


class EmployeeDeleteView(DeleteView):
    model = Employee
    success_url = reverse_lazy("employees:list")
    http_method_names = ["get", "post", "head", "options"]


    def form_valid(self, form):
        try:
            return super().form_valid(form)
        except ProtectedError:
            form.add_error(None, "This employee has payroll history or financial records. Mark them inactive instead.")
            return self.form_invalid(form)
