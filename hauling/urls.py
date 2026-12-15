from django.urls import path

from . import views

app_name = "hauling"

urlpatterns = [
    path("", views.trip_list, name="list"),
    path("new/", views.trip_create, name="create"),
    path("<int:pk>/", views.trip_detail, name="detail"),
    path("<int:pk>/edit/", views.trip_edit, name="edit"),
    path("<int:pk>/load/", views.trip_load, name="load"),
    path("<int:pk>/unload/<int:harvest_pk>/", views.trip_unload, name="unload"),
    path("<int:pk>/deliver/", views.trip_deliver, name="deliver"),
    path("<int:pk>/cancel/", views.trip_cancel, name="cancel"),
    path("vehicles/", views.vehicle_list, name="vehicles"),
    path("vehicles/<int:pk>/toggle/", views.vehicle_toggle, name="vehicle_toggle"),
]
