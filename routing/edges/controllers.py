from rest_framework import status
from rest_framework.views import APIView

from routing.edges.serializers import EdgeInputSerializer, EdgeOutputSerializer
from routing.edges.services import EdgeService
from routing.utils.responses import success_response


class EdgeListCreateController(APIView):
    def get(self, request):
        edges = EdgeService.list_edges()
        return success_response(EdgeOutputSerializer(edges, many=True).data)

    def post(self, request):
        payload = EdgeInputSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        edge = EdgeService.create_edge(data["source"], data["destination"], data["latency"])
        return success_response(EdgeOutputSerializer(edge).data, status=status.HTTP_201_CREATED)


class EdgeDetailController(APIView):
    def delete(self, request, edge_id):
        EdgeService.delete_edge(edge_id)
        return success_response(status=status.HTTP_204_NO_CONTENT)
