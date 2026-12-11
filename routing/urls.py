from django.urls import include, path

urlpatterns = [
    path("", include("routing.health.urls")),
    path("", include("routing.nodes.urls")),
    path("", include("routing.edges.urls")),
    path("", include("routing.routes.urls")),
]
