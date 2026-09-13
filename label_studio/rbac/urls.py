from django.urls import path

from .api import MemberRoleAPI, ProjectPermissionsAPI, RoleListAPI, RolePermissionDetailAPI

app_name = 'rbac'

urlpatterns = [
    path('api/rbac/roles/', RoleListAPI.as_view(), name='roles'),
    path('api/rbac/roles/<str:role>/permissions/', RolePermissionDetailAPI.as_view(), name='role-permissions'),
    path('api/rbac/members/<int:user_pk>/role/', MemberRoleAPI.as_view(), name='member-role'),
    path('api/rbac/projects/<int:pk>/permissions/', ProjectPermissionsAPI.as_view(), name='project-permissions'),
]
