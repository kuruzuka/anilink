"""
Roles used for role-based access control (RBAC).

Each user belongs to exactly one Django Group whose name is one of ROLES.
The role decides which pages the user may open.
"""

MANAGER = "Manager"
ENCODER = "Encoder"
FARMER = "Farmer"

# Tuple: the set of roles is fixed and must not change while the program runs.
ROLES = (MANAGER, ENCODER, FARMER)

# Roles that work for the cooperative (they can see all records).
STAFF_ROLES = (MANAGER, ENCODER)

# Dictionary: role -> name shown on screen.
ROLE_LABELS = {
    MANAGER: "Cooperative Manager",
    ENCODER: "Field Encoder",
    FARMER: "Farmer Member",
}


def get_role(user):
    """Return the role name of a user, or None if the user has no role."""
    if user is None or not user.is_authenticated:
        return None
    if user.is_superuser:
        return MANAGER
    group_names = set(user.groups.values_list("name", flat=True))
    for role in ROLES:
        if role in group_names:
            return role
    return None


def has_role(user, *allowed_roles):
    """True when the user's role is one of allowed_roles."""
    return get_role(user) in allowed_roles
