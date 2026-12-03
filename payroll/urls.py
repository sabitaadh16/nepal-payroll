from django.urls import path

from . import payslip_views, views

app_name = "payroll"

urlpatterns = [
    path("payslips/", payslip_views.payslips, name="payslips"),
    path("payslips/<int:pk>/", payslip_views.payslip, name="payslip"),
    path("allowances/", views.allowances, name="allowances"),
    path("overtime/", views.overtime, name="overtime"),
    path("preview/", views.preview, name="preview"),
    path("settings/", views.settings, name="settings"),
    path("advances/", views.advances, name="advances"),
    path("reimbursements/", views.reimbursements, name="reimbursements"),
    path("runs/", views.runs, name="runs"),
    path("runs/<int:pk>/", views.run_detail, name="run_detail"),
    path("runs/<int:pk>/finalize/", views.finalize, name="finalize"),
    path("runs/<int:pk>/discard/", views.discard, name="discard"),
    path("records/<int:pk>/", views.internal_record, name="internal_record"),
    path("mine/", views.my_payroll, name="my_payroll"),
    path("mine/<int:pk>/", views.my_record, name="my_record"),
]
