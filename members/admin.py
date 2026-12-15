from django.contrib import admin

from .models import Member


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ("member_id", "full_name", "barangay", "farm_area_ha", "is_active")
    search_fields = ("member_id", "full_name", "barangay")
