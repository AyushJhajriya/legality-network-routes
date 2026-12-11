from rest_framework.views import APIView

from routing.routes.serializers import (
    RouteHistoryOutputSerializer,
    RouteHistoryQuerySerializer,
    ShortestRouteInputSerializer,
    ShortestRouteOutputSerializer,
)
from routing.routes.services import RouteService
from routing.utils.responses import success_response


class ShortestRouteController(APIView):
    def post(self, request):
        payload = ShortestRouteInputSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        route = RouteService.shortest_route(**payload.validated_data)
        return success_response(ShortestRouteOutputSerializer(route).data)


class RouteHistoryController(APIView):
    def get(self, request):
        query = RouteHistoryQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        routes = RouteService.history(**query.validated_data)
        return success_response(RouteHistoryOutputSerializer(routes, many=True).data)
