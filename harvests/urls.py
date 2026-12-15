from django.urls import path

from . import views

app_name = "harvests"

urlpatterns = [
    path("", views.harvest_list, name="list"),
    path("new/", views.harvest_create, name="create"),
    path("<int:pk>/", views.harvest_detail, name="detail"),
    path("<int:pk>/edit/", views.harvest_edit, name="edit"),
    path("<int:pk>/delete/", views.harvest_delete, name="delete"),
    path("import/", views.harvest_import, name="import"),
    path("export/", views.harvest_export, name="export"),
    path("summary/", views.harvest_summary, name="summary"),
    path("mine/", views.my_harvests, name="mine"),
    path("prices/", views.price_list, name="prices"),
    path("prices/restore/", views.price_restore, name="price_restore"),
]
