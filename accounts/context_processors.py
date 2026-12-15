from .roles import ROLE_LABELS, get_role


def current_role(request):
    """Make the user's role available in every template."""
    role = get_role(getattr(request, "user", None))
    return {
        "user_role": role,
        "user_role_label": ROLE_LABELS.get(role, "No role"),
    }
