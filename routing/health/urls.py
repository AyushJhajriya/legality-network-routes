from django.urls import path

from routing.health.controllers import HealthController

urlpatterns = [
    path("health", HealthController.as_view(), name="health"),
]
