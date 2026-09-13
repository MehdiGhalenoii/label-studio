import logging

from core.permissions import ViewClassPermission, all_permissions
from django.utils.decorators import method_decorator
from drf_spectacular.utils import OpenApiParameter, extend_schema
from organizations.models import OrganizationMember
from projects.models import Project
from rest_framework import generics
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView
from users.models import User

from . import serializers
from .models import ProjectRolePermission, ProjectUserPermission, RolePermission
from .roles import (
    ALL_KNOWN_PERMISSIONS,
    DEFAULT_ROLE_PERMISSIONS,
    ORG_ROLE_CHOICES,
    ROLE_OWNER,
    ROLE_TITLES,
)

logger = logging.getLogger(__name__)


def _member_for_active_org(user_pk, organization) -> OrganizationMember:
    member = OrganizationMember.objects.filter(
        user_id=user_pk, organization=organization, deleted_at__isnull=True
    ).first()
    if member is None:
        raise NotFound('User is not a member of this organization')
    return member


@method_decorator(
    name='get',
    decorator=extend_schema(
        tags=['RBAC'],
        summary='List roles and their effective permissions',
        description='Returns every assignable role with its effective permission list and whether a custom matrix is configured.',
        responses={200: serializers.RoleOutSerializer(many=True)},
    ),
)
class RoleListAPI(generics.ListAPIView):
    permission_required = ViewClassPermission(GET=all_permissions.organizations_view)
    serializer_class = serializers.RoleOutSerializer
    pagination_class = None

    def get_queryset(self):
        return []

    def list(self, request, *args, **kwargs):
        organization = request.user.active_organization
        stored = {row.role: row for row in RolePermission.objects.filter(organization=organization)}

        data = [
            {
                'role': role,
                'title': ROLE_TITLES[role],
                'permissions': sorted(stored[role].permission_list) if role in stored else sorted(defaults),
                'source': 'custom' if role in stored else 'default',
                'editable': role != ROLE_OWNER,
            }
            for role, defaults in [(r, DEFAULT_ROLE_PERMISSIONS.get(r, [])) for r, _ in ORG_ROLE_CHOICES]
        ]
        return Response(
            {
                'all_permissions': ALL_KNOWN_PERMISSIONS,
                'roles': data,
            }
        )


@method_decorator(
    name='put',
    decorator=extend_schema(
        tags=['RBAC'],
        summary='Set the organization-wide permissions for a role',
        description='Replaces the permission matrix of a role for the active organization.',
        request=serializers.RolePermissionSerializer,
    ),
)
@method_decorator(
    name='patch',
    decorator=extend_schema(
        tags=['RBAC'],
        summary='Set the organization-wide permissions for a role',
        description='Replaces the permission matrix of a role for the active organization.',
        request=serializers.RolePermissionSerializer,
    ),
)
@method_decorator(
    name='delete',
    decorator=extend_schema(
        tags=['RBAC'],
        summary='Reset a role to its default permissions',
    ),
)
class RolePermissionDetailAPI(APIView):
    permission_required = ViewClassPermission(
        PUT=all_permissions.organizations_change,
        PATCH=all_permissions.organizations_change,
        DELETE=all_permissions.organizations_change,
    )

    def put(self, request, role):
        if role == ROLE_OWNER:
            raise ValidationError({'role': 'Owner permissions cannot be changed'})
        if role not in dict(ORG_ROLE_CHOICES):
            raise ValidationError({'role': f'Unknown role: {role}'})

        serializer = serializers.RolePermissionSerializer(data={**request.data, 'role': role})
        serializer.is_valid(raise_exception=True)

        obj, _ = RolePermission.objects.update_or_create(
            organization=request.user.active_organization,
            role=role,
            defaults={'permissions': serializer.validated_data['permissions']},
        )
        return Response({'role': role, 'permissions': obj.permission_list, 'source': 'custom'})

    def patch(self, request, role):
        return self.put(request, role)

    def delete(self, request, role):
        if role == ROLE_OWNER:
            raise ValidationError({'role': 'Owner permissions cannot be changed'})

        deleted, _ = RolePermission.objects.filter(organization=request.user.active_organization, role=role).delete()
        return Response({'role': role, 'reset': deleted > 0})


@method_decorator(
    name='get',
    decorator=extend_schema(
        tags=['RBAC'],
        summary="Get a member's role",
        parameters=[OpenApiParameter(name='user_pk', type=int, location='path')],
    ),
)
@method_decorator(
    name='patch',
    decorator=extend_schema(
        tags=['RBAC'],
        summary="Change a member's role",
        request=serializers.MemberRoleSerializer,
        parameters=[OpenApiParameter(name='user_pk', type=int, location='path')],
    ),
)
class MemberRoleAPI(APIView):
    permission_required = ViewClassPermission(
        GET=all_permissions.organizations_view,
        PATCH=all_permissions.organizations_change,
    )

    def get(self, request, user_pk):
        member = _member_for_active_org(user_pk, request.user.active_organization)
        role = ROLE_OWNER if member.is_owner else (member.role or 'AN')
        return Response({'user': member.user_id, 'role': role})

    def patch(self, request, user_pk):
        member = _member_for_active_org(user_pk, request.user.active_organization)
        if member.is_owner:
            raise PermissionDenied('The organization owner role cannot be changed')
        if member.user_id == request.user.id:
            raise PermissionDenied('You cannot change your own role')

        serializer = serializers.MemberRoleSerializer(data={**request.data, 'user': user_pk})
        serializer.is_valid(raise_exception=True)

        member.role = serializer.validated_data['role']
        member.save(update_fields=['role', 'updated_at'])
        return Response({'user': member.user_id, 'role': member.role})


@method_decorator(
    name='get',
    decorator=extend_schema(
        tags=['RBAC'],
        summary='Get project access overrides',
        description='Returns per-role and per-user permission overrides configured for this project.',
        parameters=[OpenApiParameter(name='pk', type=int, location='path')],
        responses={200: serializers.ProjectPermissionsOutSerializer},
    ),
)
@method_decorator(
    name='put',
    decorator=extend_schema(
        tags=['RBAC'],
        summary='Replace project access overrides',
        description='Replaces per-role and per-user permission overrides for this project. '
        'A null role value or absent entry means inherit from the organization role matrix.',
        parameters=[OpenApiParameter(name='pk', type=int, location='path')],
        request=serializers.ProjectPermissionsInSerializer,
        responses={200: serializers.ProjectPermissionsOutSerializer},
    ),
)
@method_decorator(
    name='patch',
    decorator=extend_schema(
        tags=['RBAC'],
        summary='Replace project access overrides',
        description='Replaces per-role and per-user permission overrides for this project. '
        'A null role value or absent entry means inherit from the organization role matrix.',
        parameters=[OpenApiParameter(name='pk', type=int, location='path')],
        request=serializers.ProjectPermissionsInSerializer,
        responses={200: serializers.ProjectPermissionsOutSerializer},
    ),
)
class ProjectPermissionsAPI(APIView):
    """Read and replace per-project permission overrides (per role and per user)."""

    permission_required = ViewClassPermission(
        GET=all_permissions.projects_view,
        PUT=all_permissions.projects_change,
        PATCH=all_permissions.projects_change,
    )

    def _project(self, request, pk) -> Project:
        project = get_object_or_404(Project.objects.filter(organization=request.user.active_organization), pk=pk)
        self.check_object_permissions(request, project)
        return project

    def get(self, request, pk):
        self._project(request, pk)

        role_rows = ProjectRolePermission.objects.filter(project_id=pk).exclude(role=ROLE_OWNER)
        user_rows = ProjectUserPermission.objects.filter(project_id=pk).select_related('user')

        return Response(
            {
                'all_permissions': ALL_KNOWN_PERMISSIONS,
                'role_titles': ROLE_TITLES,
                'roles': {row.role: row.permission_list for row in role_rows},
                'users': [{'user': row.user_id, 'permissions': row.permission_list} for row in user_rows],
            }
        )

    def put(self, request, pk):
        project = self._project(request, pk)

        serializer = serializers.ProjectPermissionsInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # an empty/absent body must never be interpreted as "delete all overrides"
        if 'roles' not in request.data and 'users' not in request.data:
            raise ValidationError('Provide at least one of "roles" or "users"')

        roles = serializer.validated_data.get('roles', {})
        users = serializer.validated_data.get('users', [])

        from django.db import transaction

        with transaction.atomic():
            # roles: mentioned roles are upserted, or reset to inherit when the value is null
            for role, permissions in roles.items():
                if permissions is None:
                    ProjectRolePermission.objects.filter(project=project, role=role).delete()
                else:
                    ProjectRolePermission.objects.update_or_create(
                        project=project, role=role, defaults={'permissions': permissions}
                    )

            # users: full replacement of user-level overrides (null permissions = remove)
            ProjectUserPermission.objects.filter(project=project).delete()
            for entry in users:
                if entry['permissions'] is None:
                    continue
                if not User.objects.filter(
                    pk=entry['user'],
                    om_through__organization=project.organization,
                    om_through__deleted_at__isnull=True,
                ).exists():
                    raise ValidationError({'users': f'User {entry["user"]} is not an organization member'})
                ProjectUserPermission.objects.create(
                    project=project, user_id=entry['user'], permissions=entry['permissions']
                )

        return self.get(request, pk)

    def patch(self, request, pk):
        return self.put(request, pk)
