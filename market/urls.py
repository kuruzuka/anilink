from django.urls import path

from . import views

app_name = "market"

urlpatterns = [
    path("", views.income_overview, name="overview"),
    path("reports/<slug:slug>/", views.report_detail, name="report"),
    path("reports/<slug:slug>/export/", views.report_export, name="report_export"),
    path("trips/<int:trip_pk>/sales/new/", views.sale_create, name="sale_create"),
    path("sales/<int:pk>/delete/", views.sale_delete, name="sale_delete"),
]
