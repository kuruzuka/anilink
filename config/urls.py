from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("", include("core.urls")),
    path("accounts/", include("accounts.urls")),
    path("members/", include("members.urls")),
    path("harvests/", include("harvests.urls")),
    path("hauling/", include("hauling.urls")),
    path("market/", include("market.urls")),
    path("admin/", admin.site.urls),
]
