"""Django-level fallbacks for errors raised outside DRF views (unknown URL, unhandled crash)."""
from django.http import JsonResponse

from routing.utils.responses import error_body

COMPACT = {"separators": (",", ":")}  # match DRF's renderer byte-for-byte


def not_found(request, exception=None):
    return JsonResponse(error_body("Not found."), status=404, json_dumps_params=COMPACT)


def server_error(request):
    return JsonResponse(error_body("Internal server error."), status=500, json_dumps_params=COMPACT)
