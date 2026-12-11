"""Every API reply goes through these two functions so status codes and bodies stay uniform."""
from rest_framework import status as http_status
from rest_framework.response import Response


def success_response(data=None, status=http_status.HTTP_200_OK):
    return Response(data, status=status)


def error_body(message, details=None):
    body = {"error": message}
    if details is not None:
        body["details"] = details
    return body


def error_response(message, status=http_status.HTTP_400_BAD_REQUEST, details=None):
    return Response(error_body(message, details), status=status)
