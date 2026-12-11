from django.urls import path

from routing.routes.controllers import RouteHistoryController, ShortestRouteController

urlpatterns = [
    path("routes/shortest", ShortestRouteController.as_view(), name="route-shortest"),
    path("routes/history", RouteHistoryController.as_view(), name="route-history"),
]
