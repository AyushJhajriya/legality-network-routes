from rest_framework import status
from rest_framework.views import APIView

from routing.nodes.serializers import NodeInputSerializer, NodeOutputSerializer
from routing.nodes.services import NodeService
from routing.utils.responses import success_response


class NodeListCreateController(APIView):
    def get(self, request):
        nodes = NodeService.list_nodes()
        return success_response(NodeOutputSerializer(nodes, many=True).data)

    def post(self, request):
        payload = NodeInputSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        node = NodeService.create_node(**payload.validated_data)
        return success_response(NodeOutputSerializer(node).data, status=status.HTTP_201_CREATED)


class NodeDetailController(APIView):
    def delete(self, request, node_id):
        NodeService.delete_node(node_id)
        return success_response(status=status.HTTP_204_NO_CONTENT)
