from routing.graph.sync import graph_sync
from routing.routes.cache import MISS, default_route_cache
from routing.routes.dao import RouteQueryDAO
from routing.utils.exceptions import ResourceNotFound, ValidationFailed


class RouteService:
    @staticmethod
    def shortest_route(source, destination):
        graph = graph_sync.current()
        missing = [name for name in (source, destination) if not graph.has_node(name)]
        if missing:
            raise ValidationFailed(f"Node(s) not found: {', '.join(missing)}")

        cache = default_route_cache()
        route = cache.get(graph_sync.version, source, destination)
        if route is MISS:
            route = graph.shortest_path(source, destination)
            cache.set(graph_sync.version, source, destination, route)

        if route is None:
            raise ResourceNotFound(f"No path exists between {source} and {destination}")
        RouteQueryDAO.create(source, destination, route.total_ns, route.path)
        return route

    @staticmethod
    def history(**filters):
        return RouteQueryDAO.search(**filters)
