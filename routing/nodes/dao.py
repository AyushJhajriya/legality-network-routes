from routing.models import Node


class NodeDAO:
    @staticmethod
    def create(name):
        return Node.objects.create(name=name)

    @staticmethod
    def list_all():
        return Node.objects.order_by("id")

    @staticmethod
    def get_by_id(node_id):
        return Node.objects.filter(pk=node_id).first()

    @staticmethod
    def get_by_names(names):
        return {node.name: node for node in Node.objects.filter(name__in=names)}

    @staticmethod
    def delete(node):
        node.delete()
