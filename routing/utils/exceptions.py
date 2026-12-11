from rest_framework import status as http_status
from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler

from routing.utils.helpers import first_message
from routing.utils.responses import error_body, error_response


class AppError(Exception):
    """Business-rule failure raised by services; the handler turns it into an error response."""

    status = http_status.HTTP_400_BAD_REQUEST

    def __init__(self, message, details=None):
        super().__init__(message)
        self.message = message
        self.details = details


class ValidationFailed(AppError):
    status = http_status.HTTP_400_BAD_REQUEST


class ResourceNotFound(AppError):
    status = http_status.HTTP_404_NOT_FOUND


def api_exception_handler(exc, context):
    if isinstance(exc, AppError):
        return error_response(exc.message, status=exc.status, details=exc.details)

    response = exception_handler(exc, context)
    if response is None:
        return None
    # Rewrite the body in place so DRF's headers (e.g. Allow on 405) survive.
    if isinstance(exc, ValidationError):
        response.data = error_body(first_message(response.data), details=response.data)
    else:
        response.data = error_body(response.data.get("detail", "Request failed."))
    return response
