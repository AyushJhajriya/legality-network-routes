from rest_framework.views import APIView

from routing.utils.responses import success_response


class HealthController(APIView):
    """Liveness probe for the load balancer; must never touch the database."""

    def get(self, request):
        return success_response({"status": "ok"})
