"""
The role_required decorator enforces RBAC on every protected view.

Usage:
    @role_required(MANAGER, ENCODER)
    def harvest_list(request): ...

* A visitor who is not logged in is sent to the login page.
* A logged-in user whose role is not allowed gets HTTP 403 (access denied),
  even if they typed the page address directly. The attempt is written
  to the audit log.
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from core.audit import log_action

from .roles import get_role


def role_required(*allowed_roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if get_role(request.user) not in allowed_roles:
                log_action(request.user, "ACCESS_DENIED", request.path)
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return login_required(wrapper)

    return decorator
