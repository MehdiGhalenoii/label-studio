from rbac.roles import ALL_KNOWN_PERMISSIONS, ORG_ROLE_CHOICES
from rest_framework import serializers


class PermissionListField(serializers.ListField):
    child = serializers.CharField()


class RolePermissionSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=ORG_ROLE_CHOICES)
    permissions = PermissionListField()

    def validate_permissions(self, permissions):
        unknown = [perm for perm in permissions if perm not in ALL_KNOWN_PERMISSIONS]
        if unknown:
            raise serializers.ValidationError('Unknown permission codes: {}'.format(', '.join(sorted(set(unknown)))))
        return permissions


class RoleOutSerializer(serializers.Serializer):
    role = serializers.CharField()
    title = serializers.CharField()
    permissions = serializers.ListField(child=serializers.CharField())
    source = serializers.ChoiceField(choices=['default', 'custom'])
    editable = serializers.BooleanField()


class MemberRoleSerializer(serializers.Serializer):
    user = serializers.IntegerField()
    role = serializers.ChoiceField(choices=ORG_ROLE_CHOICES)

    def validate_role(self, role):
        from rbac.roles import ROLE_OWNER

        if role == ROLE_OWNER:
            raise serializers.ValidationError(
                'The Owner role belongs to the organization creator and cannot be assigned'
            )
        return role


class ProjectUserPermissionInSerializer(serializers.Serializer):
    user = serializers.IntegerField()
    permissions = serializers.ListField(child=serializers.CharField(), allow_null=True)

    def validate_permissions(self, permissions):
        if permissions is None:
            return None
        unknown = [perm for perm in permissions if perm not in ALL_KNOWN_PERMISSIONS]
        if unknown:
            raise serializers.ValidationError('Unknown permission codes: {}'.format(', '.join(sorted(set(unknown)))))
        return permissions


class ProjectUserPermissionOutSerializer(serializers.Serializer):
    user = serializers.IntegerField()
    permissions = serializers.ListField(child=serializers.CharField())


class ProjectPermissionsOutSerializer(serializers.Serializer):
    all_permissions = serializers.ListField(child=serializers.CharField())
    roles = serializers.DictField(child=serializers.ListField(allow_null=True))
    users = ProjectUserPermissionOutSerializer(many=True)
    role_titles = serializers.DictField()


class ProjectPermissionsInSerializer(serializers.Serializer):
    roles = serializers.DictField(child=serializers.ListField(allow_null=True), required=False)
    users = ProjectUserPermissionInSerializer(many=True, required=False)

    def validate_roles(self, roles):
        from rbac.roles import ROLE_OWNER

        for role in roles:
            if role not in dict(ORG_ROLE_CHOICES):
                raise serializers.ValidationError(f'Unknown role: {role}')
            if role == ROLE_OWNER:
                raise serializers.ValidationError('Owner permissions cannot be overridden per project')
        return roles
