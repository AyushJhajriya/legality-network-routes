from django.urls import path

from routing.edges.controllers import EdgeDetailController, EdgeListCreateController

urlpatterns = [
    path("edges", EdgeListCreateController.as_view(), name="edge-list"),
    path("edges/<int:edge_id>", EdgeDetailController.as_view(), name="edge-detail"),
]
