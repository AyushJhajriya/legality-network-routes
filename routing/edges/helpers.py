def missing_names(requested, found):
    """Names from `requested` absent in `found`, in request order."""
    return [name for name in requested if name not in found]


def is_foreign_key_violation(constraint_name):
    return "_fk_" in (constraint_name or "")
