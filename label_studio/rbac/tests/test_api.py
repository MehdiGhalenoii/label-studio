import pytest
from organizations.models import OrganizationMember
from organizations.tests.factories import OrganizationFactory
from projects.tests.factories import ProjectFactory
from rbac.models import ProjectRolePermission, ProjectUserPermission, RolePermission
from rbac.roles import (
    ALL_KNOWN_PERMISSIONS,
    ROLE_ANNOTATOR,
    ROLE_MANAGER,
    ROLE_OWNER,
    ROLE_REVIEWER,
)
from rest_framework.test import APIClient
from tasks.tests.factories import TaskFactory
from users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


def _add_member(organization, role):
    user = UserFactory(active_organization=organization)
    OrganizationMember.objects.filter(user=user, organization=organization).update(role=role)
    return user


class TestRoleListAPI:
    def test_lists_all_roles_with_defaults(self, client):
        org = OrganizationFactory()
        client.force_authenticate(org.created_by)

        response = client.get('/api/rbac/roles/')

        assert response.status_code == 200
        roles = {r['role']: r for r in response.json()['roles']}
        assert set(roles) == {'OW', 'AD', 'MA', 'RE', 'AN'}
        assert roles['OW']['editable'] is False
        assert roles['AN']['source'] == 'default'
        assert 'projects.view' not in roles['AN']['permissions']
        assert response.json()['all_permissions'] == ALL_KNOWN_PERMISSIONS

    def test_annotator_can_read_but_not_modify_roles(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        annotator = _add_member(org, ROLE_ANNOTATOR)
        client.force_authenticate(annotator)

        assert client.get('/api/rbac/roles/').status_code == 200

        response = client.put(
            f'/api/rbac/roles/{ROLE_ANNOTATOR}/permissions/',
            {'permissions': ['projects.delete']},
            format='json',
        )
        assert response.status_code == 403


class TestRolePermissionAPI:
    def test_admin_updates_role_matrix(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        admin = _add_member(org, 'AD')
        client.force_authenticate(admin)

        response = client.put(
            f'/api/rbac/roles/{ROLE_REVIEWER}/permissions/',
            {'permissions': ['projects.view', 'tasks.view']},
            format='json',
        )

        assert response.status_code == 200
        assert sorted(response.json()['permissions']) == ['projects.view', 'tasks.view']
        stored = RolePermission.objects.get(organization=org, role=ROLE_REVIEWER)
        assert sorted(stored.permission_list) == ['projects.view', 'tasks.view']

    def test_patch_alias_updates_matrix(self, client, settings):
        """The web client sends PATCH (the API proxy only sets JSON content-type for POST/PATCH/DELETE)."""
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        admin = _add_member(org, 'AD')
        client.force_authenticate(admin)

        response = client.patch(
            f'/api/rbac/roles/{ROLE_REVIEWER}/permissions/',
            {'permissions': ['projects.view']},
            format='json',
        )

        assert response.status_code == 200
        assert sorted(RolePermission.objects.get(organization=org, role=ROLE_REVIEWER).permission_list) == [
            'projects.view'
        ]

    def test_unknown_permission_rejected(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        admin = _add_member(org, 'AD')
        client.force_authenticate(admin)

        response = client.put(
            f'/api/rbac/roles/{ROLE_REVIEWER}/permissions/',
            {'permissions': ['not.a.permission']},
            format='json',
        )

        assert response.status_code == 400

    def test_owner_role_not_editable(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        admin = _add_member(org, 'AD')
        client.force_authenticate(admin)

        response = client.put(
            f'/api/rbac/roles/{ROLE_OWNER}/permissions/',
            {'permissions': ['projects.view']},
            format='json',
        )

        assert response.status_code == 400

    def test_manager_cannot_edit_matrices(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        manager = _add_member(org, ROLE_MANAGER)
        client.force_authenticate(manager)

        response = client.put(
            f'/api/rbac/roles/{ROLE_REVIEWER}/permissions/',
            {'permissions': ['projects.view']},
            format='json',
        )

        assert response.status_code == 403

    def test_delete_resets_to_default(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        admin = _add_member(org, 'AD')
        client.force_authenticate(admin)
        RolePermission.objects.create(organization=org, role=ROLE_REVIEWER, permissions=['projects.view'])

        response = client.delete(f'/api/rbac/roles/{ROLE_REVIEWER}/permissions/')

        assert response.status_code == 200
        assert not RolePermission.objects.filter(organization=org, role=ROLE_REVIEWER).exists()


class TestMemberRoleAPI:
    def test_admin_sets_member_role(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        admin = _add_member(org, 'AD')
        member = _add_member(org, ROLE_ANNOTATOR)
        client.force_authenticate(admin)

        response = client.patch(f'/api/rbac/members/{member.id}/role/', {'role': ROLE_REVIEWER}, format='json')

        assert response.status_code == 200
        assert OrganizationMember.objects.get(user=member, organization=org).role == ROLE_REVIEWER

    def test_cannot_assign_owner_role(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        admin = _add_member(org, 'AD')
        member = _add_member(org, ROLE_ANNOTATOR)
        client.force_authenticate(admin)

        response = client.patch(f'/api/rbac/members/{member.id}/role/', {'role': ROLE_OWNER}, format='json')

        assert response.status_code == 400

    def test_cannot_change_own_role(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        admin = _add_member(org, 'AD')
        client.force_authenticate(admin)

        response = client.patch(f'/api/rbac/members/{admin.id}/role/', {'role': ROLE_ANNOTATOR}, format='json')

        assert response.status_code == 403

    def test_get_member_role_owner_derived(self, client):
        org = OrganizationFactory()
        client.force_authenticate(org.created_by)

        response = client.get(f'/api/rbac/members/{org.created_by.id}/role/')

        assert response.status_code == 200
        assert response.json() == {'user': org.created_by.id, 'role': ROLE_OWNER}


class TestProjectPermissionsAPI:
    def test_full_roundtrip(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        project = ProjectFactory(organization=org)
        admin = _add_member(org, 'AD')
        annotator = _add_member(org, ROLE_ANNOTATOR)
        client.force_authenticate(admin)

        payload = {
            'roles': {ROLE_ANNOTATOR: ['projects.view', 'projects.change', 'tasks.view']},
            'users': [{'user': annotator.id, 'permissions': ['projects.view']}],
        }
        response = client.put(f'/api/rbac/projects/{project.id}/permissions/', payload, format='json')

        assert response.status_code == 200
        assert response.json()['roles'][ROLE_ANNOTATOR] == ['projects.view', 'projects.change', 'tasks.view']
        assert response.json()['users'] == [{'user': annotator.id, 'permissions': ['projects.view']}]

        # user-level override only grants projects.view: rename refused, delete refused
        client.force_authenticate(annotator)
        response = client.patch(f'/api/projects/{project.id}/', {'title': 'renamed'}, format='json')
        assert response.status_code == 403
        response = client.delete(f'/api/projects/{project.id}/')
        assert response.status_code == 403

        # admin (org matrix) can still rename
        client.force_authenticate(admin)
        response = client.patch(f'/api/projects/{project.id}/', {'title': 'renamed'}, format='json')
        assert response.status_code == 200

    def test_patch_alias_roundtrip(self, client, settings):
        """The web client sends PATCH; an empty body must never wipe existing overrides."""
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        project = ProjectFactory(organization=org)
        admin = _add_member(org, 'AD')
        annotator = _add_member(org, ROLE_ANNOTATOR)
        client.force_authenticate(admin)

        payload = {
            'roles': {ROLE_ANNOTATOR: ['projects.view', 'tasks.view']},
            'users': [{'user': annotator.id, 'permissions': ['projects.view']}],
        }
        response = client.patch(f'/api/rbac/projects/{project.id}/permissions/', payload, format='json')
        assert response.status_code == 200

        # regression: empty/absent body (e.g. a mis-serialized request) must not delete overrides
        response = client.patch(f'/api/rbac/projects/{project.id}/permissions/', {}, format='json')
        assert response.status_code == 400

        from rbac.models import ProjectUserPermission

        assert ProjectUserPermission.objects.filter(project=project, user=annotator).exists()

    def test_null_role_value_resets_override(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        project = ProjectFactory(organization=org)
        admin = _add_member(org, 'AD')
        client.force_authenticate(admin)
        ProjectRolePermission.objects.create(project=project, role=ROLE_ANNOTATOR, permissions=['projects.view'])

        response = client.put(
            f'/api/rbac/projects/{project.id}/permissions/', {'roles': {ROLE_ANNOTATOR: None}}, format='json'
        )

        assert response.status_code == 200
        assert not ProjectRolePermission.objects.filter(project=project).exists()

    def test_non_member_user_rejected(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        project = ProjectFactory(organization=org)
        admin = _add_member(org, 'AD')
        client.force_authenticate(admin)
        stranger = UserFactory()

        response = client.put(
            f'/api/rbac/projects/{project.id}/permissions/',
            {'users': [{'user': stranger.id, 'permissions': ['projects.view']}]},
            format='json',
        )

        assert response.status_code == 400

    def test_annotator_cannot_configure(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        project = ProjectFactory(organization=org)
        annotator = _add_member(org, ROLE_ANNOTATOR)
        client.force_authenticate(annotator)

        response = client.put(
            f'/api/rbac/projects/{project.id}/permissions/',
            {'roles': {ROLE_ANNOTATOR: ['projects.view']}},
            format='json',
        )

        assert response.status_code == 403


class TestCrossProjectIsolation:
    """Nested collection routes must enforce the per-project gate, not just org matrices."""

    def setup_method(self):
        self.org = OrganizationFactory()
        self.hidden = ProjectFactory(organization=self.org)
        self.allowed = ProjectFactory(organization=self.org)
        self.hidden_task = TaskFactory(project=self.hidden)
        self.allowed_task = TaskFactory(project=self.allowed)
        self.annotator = _add_member(self.org, ROLE_ANNOTATOR)
        self.allowed.add_collaborator(self.annotator)

    def test_project_nested_task_list_blocked_for_non_member(self, client, settings):
        settings.RBAC_ENABLED = True
        client.force_authenticate(self.annotator)

        assert client.get(f'/api/projects/{self.hidden.id}/tasks/').status_code == 403
        assert client.get(f'/api/projects/{self.allowed.id}/tasks/').status_code == 200

    def test_task_annotations_blocked_for_non_member_task(self, client, settings):
        settings.RBAC_ENABLED = True
        client.force_authenticate(self.annotator)

        assert client.get(f'/api/tasks/{self.hidden_task.id}/annotations/').status_code == 403
        response = client.post(f'/api/tasks/{self.hidden_task.id}/annotations/', {'result': []}, format='json')
        assert response.status_code == 403

        assert client.get(f'/api/tasks/{self.allowed_task.id}/annotations/').status_code == 200
        response = client.post(f'/api/tasks/{self.allowed_task.id}/annotations/', {'result': []}, format='json')
        assert response.status_code == 201

    def test_project_next_task_blocked_for_non_member(self, client, settings):
        settings.RBAC_ENABLED = True
        client.force_authenticate(self.annotator)

        assert client.get(f'/api/projects/{self.hidden.id}/next/').status_code == 403

    def test_global_task_list_only_visible_projects(self, client, settings):
        settings.RBAC_ENABLED = True
        client.force_authenticate(self.annotator)

        hidden_response = client.get(f'/api/tasks/?project={self.hidden.id}')
        assert hidden_response.status_code == 403

        allowed_response = client.get(f'/api/tasks/?project={self.allowed.id}')
        assert allowed_response.status_code == 200
        payload = allowed_response.json()
        task_ids = {t['id'] for t in payload.get('tasks') or payload.get('results') or []}
        assert self.allowed_task.id in task_ids

    def test_dm_project_state_blocked_for_non_member(self, client, settings):
        settings.RBAC_ENABLED = True
        client.force_authenticate(self.annotator)

        response = client.get(f'/api/dm/project/?project={self.hidden.id}')

        assert response.status_code == 403


class TestProjectCrudEnforcement:
    def test_project_list_endpoint_restriction(self, client, settings):
        """GET /api/projects/ must not 403 for annotators: rows are filtered instead."""
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        granted = ProjectFactory(organization=org)
        ProjectFactory(organization=org)
        annotator = _add_member(org, ROLE_ANNOTATOR)
        client.force_authenticate(annotator)

        response = client.get('/api/projects/')
        assert response.status_code == 200
        assert response.json()['count'] == 0

        ProjectUserPermission.objects.create(project=granted, user=annotator, permissions=['projects.view'])
        response = client.get('/api/projects/')
        assert response.status_code == 200
        assert [p['id'] for p in response.json()['results']] == [granted.id]

    def test_project_list_shows_member_projects(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        member_project = ProjectFactory(organization=org)
        ProjectFactory(organization=org)
        annotator = _add_member(org, ROLE_ANNOTATOR)
        member_project.add_collaborator(annotator)
        client.force_authenticate(annotator)

        response = client.get('/api/projects/')

        assert response.status_code == 200
        assert [p['id'] for p in response.json()['results']] == [member_project.id]

    def test_annotator_cannot_create_project(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        annotator = _add_member(org, ROLE_ANNOTATOR)
        client.force_authenticate(annotator)

        response = client.post('/api/projects/', {'title': 'nope', 'label_config': '<View></View>'}, format='json')

        assert response.status_code == 403

    def test_annotator_cannot_delete_project(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        project = ProjectFactory(organization=org)
        annotator = _add_member(org, ROLE_ANNOTATOR)
        client.force_authenticate(annotator)

        response = client.delete(f'/api/projects/{project.id}/')

        assert response.status_code == 403

    def test_manager_can_create_project(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        manager = _add_member(org, ROLE_MANAGER)
        client.force_authenticate(manager)

        response = client.post(
            '/api/projects/', {'title': 'manager project', 'label_config': '<View></View>'}, format='json'
        )

        assert response.status_code == 201

    def test_whoami_reflects_effective_permissions(self, client, settings):
        settings.RBAC_ENABLED = True
        org = OrganizationFactory()
        annotator = _add_member(org, ROLE_ANNOTATOR)
        client.force_authenticate(annotator)

        response = client.get('/api/current-user/whoami')

        assert response.status_code == 200
        permissions = response.json()['permissions']
        assert 'projects.view' not in permissions
        assert 'projects.create' not in permissions
