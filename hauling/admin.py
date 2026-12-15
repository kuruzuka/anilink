from django.contrib import admin

from .models import HaulingTrip, TripLoad, Vehicle

admin.site.register(Vehicle)
admin.site.register(HaulingTrip)
admin.site.register(TripLoad)
