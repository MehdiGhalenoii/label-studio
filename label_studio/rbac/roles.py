"""Role constants and default permission matrices.

Roles mirror the Label Studio Enterprise codes so the frontend enums stay compatible:
OW=Owner, AD=Admin, MA=Manager, RE=Reviewer, AN=Annotator.
"""

from core.permissions import all_permissions

ROLE_OWNER = 'OW'
ROLE_ADMIN = 'AD'
ROLE_MANAGER = 'MA'
ROLE_REVIEWER = 'RE'
ROLE_ANNOTATOR = 'AN'

ORG_ROLE_CHOICES = (
    (ROLE_OWNER, 'Owner'),
    (ROLE_ADMIN, 'Admin'),
    (ROLE_MANAGER, 'Manager'),
    (ROLE_REVIEWER, 'Reviewer'),
    (ROLE_ANNOTATOR, 'Annotator'),
)

ROLE_TITLES = dict(ORG_ROLE_CHOICES)

ALL_KNOWN_PERMISSIONS = [perm for _, perm in all_permissions]

_annotator_permissions = [
    all_permissions.organizations_view,
    all_permissions.tasks_view,
    all_permissions.annotations_create,
    all_permissions.annotations_view,
    all_permissions.annotations_change,
    all_permissions.views_view,
    all_permissions.views_create,
    all_permissions.views_change,
    all_permissions.views_delete,
    all_permissions.actions_perform,
    all_permissions.predictions_any,
    all_permissions.avatar_any,
    all_permissions.users_token_any,
    all_permissions.labels_view,
]

_reviewer_permissions = _annotator_permissions + [
    all_permissions.annotations_delete,
    all_permissions.tasks_change,
]

# Org-wide `projects.view` means "can access every project in the org". Only
# Admins get it by default; other roles must be granted projects explicitly
# (project team membership, per-project role/user overrides).
_manager_permissions = [
    perm
    for perm in ALL_KNOWN_PERMISSIONS
    if perm
    not in (
        all_permissions.organizations_create,
        all_permissions.organizations_change,
        all_permissions.organizations_delete,
        all_permissions.projects_view,
    )
]

# Owners are handled by the engine directly (organization creator always has full access)
DEFAULT_ROLE_PERMISSIONS = {
    ROLE_ADMIN: list(ALL_KNOWN_PERMISSIONS),
    ROLE_MANAGER: _manager_permissions,
    ROLE_REVIEWER: _reviewer_permissions,
    ROLE_ANNOTATOR: _annotator_permissions,
}

ASSIGNABLE_ROLES = (ROLE_ADMIN, ROLE_MANAGER, ROLE_REVIEWER, ROLE_ANNOTATOR)
