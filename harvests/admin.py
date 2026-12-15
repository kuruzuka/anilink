from django.contrib import admin

from .models import Harvest


@admin.register(Harvest)
class HarvestAdmin(admin.ModelAdmin):
    list_display = ("id", "member", "crop", "grade", "weight_kg", "price_per_kg", "value", "harvest_date", "source")
    list_filter = ("crop", "grade", "source")
    search_fields = ("member__member_id", "member__full_name")
