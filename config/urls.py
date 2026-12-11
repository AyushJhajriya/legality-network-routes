from django.conf import settings
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("", include("routing.urls")),
]

if settings.ADMIN_ENABLED:  # disable in production or expose only on an internal network
    urlpatterns.append(path("admin/", admin.site.urls))

handler404 = "routing.utils.handlers.not_found"
handler500 = "routing.utils.handlers.server_error"
