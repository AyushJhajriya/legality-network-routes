from rest_framework import status

from routing.utils.exceptions import AppError, ResourceNotFound, ValidationFailed
from routing.utils.responses import error_response, success_response


class TestSuccessResponse:
    def test_defaults_to_200_with_body_unchanged(self):
        response = success_response({"id": 1, "name": "ServerA"})

        assert response.status_code == status.HTTP_200_OK
        assert response.data == {"id": 1, "name": "ServerA"}

    def test_uses_given_status(self):
        assert success_response({"id": 1}, status=status.HTTP_201_CREATED).status_code == 201

    def test_no_content_has_no_body(self):
        response = success_response(status=status.HTTP_204_NO_CONTENT)

        assert response.status_code == 204
        assert response.data is None


class TestErrorResponse:
    def test_defaults_to_400_with_error_message(self):
        response = error_response("Something is wrong.")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data == {"error": "Something is wrong."}

    def test_includes_details_and_status_when_given(self):
        response = error_response("name: required", status=422, details={"name": ["required"]})

        assert response.status_code == 422
        assert response.data == {"error": "name: required", "details": {"name": ["required"]}}


class TestAppErrors:
    def test_carry_their_http_status(self):
        assert ValidationFailed("x").status == 400
        assert ResourceNotFound("x").status == 404
        assert AppError("x").status == 400

    def test_keep_message_and_details(self):
        error = ValidationFailed("bad", details={"f": ["bad"]})

        assert (error.message, error.details) == ("bad", {"f": ["bad"]})
