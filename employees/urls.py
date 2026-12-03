from django.urls import path

from core.access import staff_required

from . import views

app_name = "employees"

urlpatterns = [
    path("", staff_required(views.EmployeeListView.as_view()), name="list"),
    path("add/", staff_required(views.EmployeeCreateView.as_view()), name="add"),
    path("<int:pk>/", staff_required(views.EmployeeDetailView.as_view()), name="detail"),
    path("<int:pk>/edit/", staff_required(views.EmployeeUpdateView.as_view()), name="edit"),
    path("<int:pk>/delete/", staff_required(views.EmployeeDeleteView.as_view()), name="delete"),
]
