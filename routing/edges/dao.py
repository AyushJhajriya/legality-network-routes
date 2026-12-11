from routing.models import Edge


class EdgeDAO:
    @staticmethod
    def create(source, destination, latency_ns):
        return Edge.objects.create(source=source, destination=destination, latency_ns=latency_ns)

    @staticmethod
    def list_all():
        return Edge.objects.select_related("source", "destination").order_by("id")

    @staticmethod
    def get_by_id(edge_id):
        return Edge.objects.select_related("source", "destination").filter(pk=edge_id).first()

    @staticmethod
    def delete(edge):
        edge.delete()
