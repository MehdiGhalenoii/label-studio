"""RBAC permission resolution engine.

Precedence for a permission check on an object belonging to a project:
  1. user-level per-project override (ProjectUserPermission)
  2. role-level per-project override (ProjectRolePermission)
  3. project-access gate: without org-wide projects.view the user must belong
     to the project team (creator or member); membership implies projects.view
  4. organization-wide role matrix (RolePermission, falling back to role defaults)
  5. deny

Organization owners (the creator) always have full access.
When RBAC_ENABLED is off, every check degrades to "is the user authenticated"
(the historical open-source behavior).
"""

import logging

from django.conf import settings

logger = logging.getLogger(__name__)


def rbac_enabled() -> bool:
    return getattr(settings, 'RBAC_ENABLED', False)


def _request_cache() -> dict:
    """Per-request memo dict to avoid repeated queries within one request cycle."""
    from core.current_request import get_current_request

    request = get_current_request()
    if request is None:
        return {}
    if not hasattr(request, '_rbac_cache'):
        request._rbac_cache = {}
    return request._rbac_cache


def get_org_role(user, organization=None):
    """Return the role code of the user in their active org, or None when not a member."""
    from organizations.models import OrganizationMember
    from rbac.roles import ROLE_ANNOTATOR, ROLE_OWNER

    if user is None or not getattr(user, 'is_authenticated', False):
        return None

    organization = organization or user.active_organization
    if organization is None:
        return None

    cache = _request_cache()
    key = f'role:{organization.pk}:{user.pk}'
    if key in cache:
        return cache[key]

    member = OrganizationMember.objects.filter(user=user, organization=organization, deleted_at__isnull=True).first()
    role = None
    if member is not None:
        # ownership is derived from the org creator and cannot be overridden by the role column
        role = ROLE_OWNER if member.is_owner else (member.role or ROLE_ANNOTATOR)

    cache[key] = role
    return role


def get_org_permissions(organization, role) -> set:
    """Effective organization-wide permission set for a role (custom matrix or shipped default)."""
    from rbac.models import RolePermission
    from rbac.roles import DEFAULT_ROLE_PERMISSIONS, ROLE_OWNER

    if role is None:
        return set()
    if role == ROLE_OWNER:
        from rbac.roles import ALL_KNOWN_PERMISSIONS

        return set(ALL_KNOWN_PERMISSIONS)

    cache = _request_cache()
    key = f'orgperms:{organization.pk}:{role}'
    if key in cache:
        return cache[key]

    stored = RolePermission.objects.filter(organization=organization, role=role).first()
    permissions = set(stored.permission_list) if stored is not None else set(DEFAULT_ROLE_PERMISSIONS.get(role, []))

    cache[key] = permissions
    return permissions


def project_from_obj(obj):
    """Best-effort resolution of the project an object belongs to."""
    from projects.models import Project

    if obj is None:
        return None
    if isinstance(obj, Project):
        return obj
    project = getattr(obj, 'project', None)
    if project is not None:
        return project
    task = getattr(obj, 'task', None)
    if task is not None:
        return getattr(task, 'project', None)
    return None


def _project_user_override(user, project, perm) -> bool | None:
    from rbac.models import ProjectUserPermission

    cache = _request_cache()
    key = f'uovr:{project.pk}:{user.pk}'
    if key not in cache:
        row = ProjectUserPermission.objects.filter(project=project, user=user).first()
        cache[key] = list(row.permissions) if row is not None else None
    permissions = cache[key]
    if permissions is None:
        return None
    return perm in permissions


def _project_role_override(role, project, perm) -> bool | None:
    from rbac.models import ProjectRolePermission

    if role is None:
        return None
    cache = _request_cache()
    key = f'rovr:{project.pk}:{role}'
    if key not in cache:
        row = ProjectRolePermission.objects.filter(project=project, role=role).first()
        cache[key] = list(row.permissions) if row is not None else None
    permissions = cache[key]
    if permissions is None:
        return None
    return perm in permissions


def get_context_object(kind: str, pk):
    """Fetch (and request-cache) a Project or Task used as permission context."""
    from projects.models import Project
    from tasks.models import Task

    cache = _request_cache()
    key = f'ctx:{kind}:{pk}'
    if key not in cache:
        model = Project if kind == 'project' else Task
        cache[key] = model.objects.filter(pk=pk).first()
    return cache[key]


def _has_project_access(user, project) -> bool:
    """True when the user belongs to the project team (creator or enabled member)."""
    from projects.models import ProjectMember

    if project.created_by_id == user.pk:
        return True
    return ProjectMember.objects.filter(project=project, user=user, enabled=True).exists()


def user_has_perm(user, perm: str, obj=None) -> bool:
    """Main entry point: may the user perform the action guarded by `perm` on `obj`?"""
    if user is None or not getattr(user, 'is_authenticated', False):
        return False

    if not rbac_enabled():
        # historical OSS behavior: any authenticated user can do anything
        return True

    organization = user.active_organization
    if organization is None:
        return False

    role = get_org_role(user, organization)
    if role is None:
        return False

    org_permissions = get_org_permissions(organization, role)
    project = project_from_obj(obj)

    if project is not None:
        user_override = _project_user_override(user, project, perm)
        if user_override is not None:
            return user_override
        role_override = _project_role_override(role, project, perm)
        if role_override is not None:
            return role_override

        # Org-wide projects.view = "may access every project"; without it the user
        # must belong to the project team, and membership implies visibility.
        if all_permissions_projects_view() not in org_permissions:
            if not _has_project_access(user, project):
                return False
            if perm == all_permissions_projects_view():
                return True

    elif perm == all_permissions_projects_view():
        # Collection endpoints (e.g. GET /api/projects/) pass no object: any org
        # member may call them, rows are restricted by filter_projects_visible.
        return True

    return perm in org_permissions


def effective_permissions(user) -> list:
    """All permissions the user holds organization-wide (used by whoami)."""
    from core.permissions import all_permissions
    from rbac.roles import ROLE_OWNER

    if user is None or not getattr(user, 'is_authenticated', False):
        return []

    if not rbac_enabled():
        return [perm for _, perm in all_permissions]

    organization = user.active_organization
    if organization is None:
        return []

    role = get_org_role(user, organization)
    if role is None:
        return []
    if role == ROLE_OWNER:
        return [perm for _, perm in all_permissions]

    permissions = get_org_permissions(organization, role)
    return [perm for _, perm in all_permissions if perm in permissions]


def filter_projects_visible(user, queryset):
    """Restrict a project queryset to the projects the user may access.

    Owners/Admins (and roles whose org matrix grants projects.view) see every
    project; everyone else sees only projects they created, belong to as team
    members, or that were explicitly granted via per-project role/user overrides.
    """
    from projects.models import Project, ProjectMember
    from rbac.models import ProjectRolePermission, ProjectUserPermission
    from rbac.roles import ROLE_ADMIN, ROLE_OWNER

    if not rbac_enabled():
        return queryset

    if not getattr(settings, 'RBAC_RESTRICT_PROJECT_VISIBILITY', True):
        return queryset

    organization = user.active_organization
    role = get_org_role(user, organization)
    if role is None:
        return Project.objects.none()

    if role in (ROLE_OWNER, ROLE_ADMIN):
        return queryset

    if all_permissions_projects_view() in get_org_permissions(organization, role):
        return queryset

    # JSONField __contains is not portable (unsupported on SQLite); evaluate in Python
    allowed_role_overrides = {
        row.project_id
        for row in ProjectRolePermission.objects.filter(project__organization=organization, role=role)
        if all_permissions_projects_view() in (row.permissions or [])
    }
    allowed_user_overrides = {
        row.project_id
        for row in ProjectUserPermission.objects.filter(project__organization=organization, user=user)
        if all_permissions_projects_view() in (row.permissions or [])
    }
    member_project_ids = set(
        ProjectMember.objects.filter(project__organization=organization, user=user, enabled=True).values_list(
            'project_id', flat=True
        )
    )
    created_project_ids = set(
        Project.objects.filter(organization=organization, created_by=user).values_list('id', flat=True)
    )

    return queryset.filter(
        id__in=member_project_ids | created_project_ids | allowed_role_overrides | allowed_user_overrides
    )


def all_permissions_projects_view() -> str:
    from core.permissions import all_permissions

    return all_permissions.projects_view
