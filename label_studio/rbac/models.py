from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _
from organizations.models import Organization
from rbac.roles import ORG_ROLE_CHOICES, ROLE_ANNOTATOR


class PermissionMixin(models.Model):
    """Shared behavior for permission-list models: validation + list access."""

    class Meta:
        abstract = True

    def clean_permissions(self):
        from rbac.roles import ALL_KNOWN_PERMISSIONS

        permissions = self.permissions or []
        unknown = [perm for perm in permissions if perm not in ALL_KNOWN_PERMISSIONS]
        if unknown:
            raise ValueError('Unknown permission codes: {}'.format(', '.join(sorted(set(unknown)))))

    def save(self, *args, **kwargs):
        self.clean_permissions()
        super().save(*args, **kwargs)

    @property
    def permission_list(self) -> list:
        return list(self.permissions or [])


class RolePermission(PermissionMixin, models.Model):
    """Organization-wide permission matrix for a role (fallback for all projects)."""

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name='role_permissions', help_text='Organization ID'
    )
    role = models.CharField(_('role'), max_length=2, choices=ORG_ROLE_CHOICES)
    permissions = models.JSONField(_('permissions'), default=list, blank=True)
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['organization', 'role'], name='unique_organization_role_permissions'),
        ]

    def __str__(self):
        return f'RolePermission(org={self.organization_id}, role={self.role})'


class ProjectRolePermission(PermissionMixin, models.Model):
    """Per-project permission override for a role. Absent row = inherit from the org matrix."""

    project = models.ForeignKey(
        'projects.Project', on_delete=models.CASCADE, related_name='rbac_role_permissions', help_text='Project ID'
    )
    role = models.CharField(_('role'), max_length=2, choices=ORG_ROLE_CHOICES)
    permissions = models.JSONField(_('permissions'), default=list, blank=True)
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['project', 'role'], name='unique_project_role_permissions'),
        ]

    def __str__(self):
        return f'ProjectRolePermission(project={self.project_id}, role={self.role})'


class ProjectUserPermission(PermissionMixin, models.Model):
    """Per-project permission override for a specific user. Highest per-project precedence."""

    project = models.ForeignKey(
        'projects.Project', on_delete=models.CASCADE, related_name='rbac_user_permissions', help_text='Project ID'
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='rbac_project_permissions',
        help_text='User ID',
    )
    permissions = models.JSONField(_('permissions'), default=list, blank=True)
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['project', 'user'], name='unique_project_user_permissions'),
        ]

    def __str__(self):
        return f'ProjectUserPermission(project={self.project_id}, user={self.user_id})'


# Role default used when a member row has no explicit role (legacy rows from before RBAC)
DEFAULT_MEMBER_ROLE = ROLE_ANNOTATOR
