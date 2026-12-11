from django.urls import path

from routing.nodes.controllers import NodeDetailController, NodeListCreateController

urlpatterns = [
    path("nodes", NodeListCreateController.as_view(), name="node-list"),
    path("nodes/<int:node_id>", NodeDetailController.as_view(), name="node-detail"),
]
