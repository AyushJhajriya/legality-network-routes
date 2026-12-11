import hmac

from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed, NotAuthenticated

HEADER = "X-API-Key"


class ApiClient:
    """The caller behind a valid API key; keys identify services, not people."""

    is_authenticated = True


class ApiKeyAuthentication(BaseAuthentication):
    def authenticate(self, request):
        key = request.headers.get(HEADER)
        if key is None:
            raise NotAuthenticated(f"Missing {HEADER} header.")
        supplied = key.encode()
        # compare_digest takes the same time wherever the strings differ, so timing can't reveal a key.
        if not any(hmac.compare_digest(supplied, valid.encode()) for valid in settings.API_KEYS):
            raise AuthenticationFailed("Invalid API key.")
        return ApiClient(), None

    def authenticate_header(self, request):
        return HEADER
