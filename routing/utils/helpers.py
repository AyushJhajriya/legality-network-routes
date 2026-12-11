from rest_framework.settings import api_settings


def first_message(errors):
    """Flatten DRF's nested errors to one readable line, e.g. 'name: This field is required.'"""
    if isinstance(errors, dict):
        field, value = next(iter(errors.items()))
        prefix = "" if field == api_settings.NON_FIELD_ERRORS_KEY else f"{field}: "
        return prefix + first_message(value)
    if isinstance(errors, list):
        return first_message(errors[0])
    return str(errors)


def violated_constraint(integrity_error):
    diag = getattr(integrity_error.__cause__, "diag", None)
    return getattr(diag, "constraint_name", None)
