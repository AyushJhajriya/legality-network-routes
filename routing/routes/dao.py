from routing.models import RouteQuery


class RouteQueryDAO:
    @staticmethod
    def create(source, destination, total_latency_ns, path):
        return RouteQuery.objects.create(
            source=source, destination=destination, total_latency_ns=total_latency_ns, path=list(path)
        )

    @staticmethod
    def search(limit, source=None, destination=None, date_from=None, date_to=None):
        queryset = RouteQuery.objects.all()
        if source is not None:
            queryset = queryset.filter(source=source)
        if destination is not None:
            queryset = queryset.filter(destination=destination)
        if date_from is not None:
            queryset = queryset.filter(created_at__gte=date_from)
        if date_to is not None:
            queryset = queryset.filter(created_at__lte=date_to)
        return queryset.order_by("-created_at", "-id")[:limit]
