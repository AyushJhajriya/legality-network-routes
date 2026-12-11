"""Read-only admin: edits here would bypass graph_write(), so workers' in-memory graphs would never see them."""
from django.contrib import admin

from routing.models import Edge, GraphChange, GraphState, Node, RouteQuery
from routing.utils.units import ns_to_ms


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Node)
class NodeAdmin(ReadOnlyAdmin):
    list_display = ["id", "name"]
    search_fields = ["name"]
    ordering = ["id"]


@admin.register(Edge)
class EdgeAdmin(ReadOnlyAdmin):
    list_display = ["id", "source", "destination", "latency_ms"]
    list_select_related = ["source", "destination"]
    search_fields = ["source__name", "destination__name"]
    ordering = ["id"]

    @admin.display(description="latency (ms)", ordering="latency_ns")
    def latency_ms(self, edge):
        return ns_to_ms(edge.latency_ns)


@admin.register(RouteQuery)
class RouteQueryAdmin(ReadOnlyAdmin):
    list_display = ["id", "source", "destination", "total_latency_ms", "path", "created_at"]
    search_fields = ["source", "destination"]
    date_hierarchy = "created_at"
    ordering = ["-created_at"]

    @admin.display(description="total latency (ms)", ordering="total_latency_ns")
    def total_latency_ms(self, route):
        return ns_to_ms(route.total_latency_ns)


@admin.register(GraphChange)
class GraphChangeAdmin(ReadOnlyAdmin):
    list_display = ["version", "op", "args", "created_at"]
    list_filter = ["op"]
    ordering = ["-version"]


@admin.register(GraphState)
class GraphStateAdmin(ReadOnlyAdmin):
    list_display = ["id", "version"]
