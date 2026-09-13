"""DRF permission class enforcing view-declared permission_required codenames via RBAC.

Most Label Studio API views already declare `permission_required` as a
ViewClassPermission (HTTP method -> codename map) or a plain string. This class
turns that metadata into actual enforcement through rbac.engine.
No-ops entirely when RBAC is disabled.
"""

import re

from rest_framework.permissions import BasePermission


class RbacPermission(BasePermission):
    def has_permission(self, request, view):
        codename = self._codename(view, request)
        if codename is None:
            return True

        from rbac.engine import user_has_perm

        return user_has_perm(request.user, codename, self._context_object(request, view))

    def has_object_permission(self, request, view, obj):
        codename = self._codename(view, request)
        if codename is None:
            return True

        from rbac.engine import user_has_perm

        return user_has_perm(request.user, codename, obj)

    @staticmethod
    def _context_object(request, view):
        """Resolve a Project/Task from URL kwargs for nested collection routes.

        List/create endpoints under /api/projects/<pk>/... and /api/tasks/<pk>/...
        never go through get_object(), so without this the engine's per-project
        gate would be bypassed for them.
        """
        match = getattr(request, 'resolver_match', None)
        kwargs = getattr(view, 'kwargs', None) or {}
        if match is None or 'pk' not in kwargs:
            return None

        app_name = (match.app_name or '').split(':')[-1]
        route = match.route or ''

        if app_name == 'projects' or re.search(r'projects/<int:pk>(/|$)', route):
            kind = 'project'
        elif app_name == 'tasks' or re.search(r'tasks/<int:pk>(/|$)', route):
            kind = 'task'
        else:
            return None

        from rbac.engine import get_context_object

        return get_context_object(kind, kwargs['pk'])

    @staticmethod
    def _codename(view, request):
        from core.permissions import ViewClassPermission

        required = getattr(view, 'permission_required', None)
        if required is None:
            return None
        if isinstance(required, ViewClassPermission):
            return getattr(required, request.method, None)
        if isinstance(required, str):
            return required
        return None
