"""Drop org-wide projects.view from non-admin role matrices.

Only Admins (and the Owner) keep org-wide "see every project" access by
default. Managers, Reviewers and Annotators must be granted projects
explicitly: project team membership, per-project role/user overrides, or a
deliberate org-matrix grant.
"""

from django.db import migrations

STRIPPED_ROLES = ('MA', 'RE', 'AN')
PROJECTS_VIEW = 'projects.view'


def strip_projects_view(apps, schema_editor):
    RolePermission = apps.get_model('rbac', 'RolePermission')
    for row in RolePermission.objects.filter(role__in=STRIPPED_ROLES):
        permissions = row.permissions or []
        if PROJECTS_VIEW in permissions:
            row.permissions = [perm for perm in permissions if perm != PROJECTS_VIEW]
            row.save(update_fields=['permissions'])


def restore_projects_view(apps, schema_editor):
    # Cannot be restored automatically: admins who want the grant back can
    # re-enable it in the organization Roles matrix.
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('rbac', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(strip_projects_view, restore_projects_view),
    ]
