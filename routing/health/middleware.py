from django.http import JsonResponse

from routing.utils.handlers import COMPACT


class HealthCheckMiddleware:
    """Liveness probe answered before anything reads the Host header.

    AWS ALB health checks send the task's private IP as Host, which ALLOWED_HOSTS rejects.
    Never touches the database.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/health" and request.method in ("GET", "HEAD"):
            return JsonResponse({"status": "ok"}, json_dumps_params=COMPACT)
        return self.get_response(request)
