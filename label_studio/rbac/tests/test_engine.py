import pytest
from organizations.models import OrganizationMember
from organizations.tests.factories import OrganizationFactory
from projects.tests.factories import ProjectFactory
from rbac.engine import (
    effective_permissions,
    filter_projects_visible,
    get_org_permissions,
    get_org_role,
    user_has_perm,
)
from rbac.models import ProjectRolePermission, ProjectUserPermission, RolePermission
from rbac.roles import (
    ROLE_ADMIN,
    ROLE_ANNOTATOR,
    ROLE_MANAGER,
    ROLE_OWNER,
    ROLE_REVIEWER,
)
from users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _member_with_role(organization, role):
    user = UserFactory(active_organization=organization)
    OrganizationMember.objects.filter(user=user, organization=organization).update(role=role)
    return user


class TestRoleResolution:
    def test_owner_role_is_derived_from_created_by(self):
        org = OrganizationFactory()
        assert get_org_role(org.created_by, org) == ROLE_OWNER

    def test_member_role_from_column(self):
        org = OrganizationFactory()
        user = _member_with_role(org, ROLE_MANAGER)
        assert get_org_role(user, org) == ROLE_MANAGER

    def test_legacy_blank_role_falls_back_to_annotator(self):
        org = OrganizationFactory()
        user = _member_with_role(org, '')
        assert get_org_role(user, org) == ROLE_ANNOTATOR

    def test_non_member_has_no_role(self):
        org = OrganizationFactory()
        stranger = UserFactory()
        assert get_org_role(stranger, org) is None


class TestDefaultMatrices:
    def setup_method(self):
        self.org = OrganizationFactory()

    def test_owner_gets_everything(self):
        assert 'organizations.delete' in get_org_permissions(self.org, ROLE_OWNER)

    def test_annotator_matrix(self):
        perms = get_org_permissions(self.org, ROLE_ANNOTATOR)
        assert 'projects.view' not in perms
        assert 'annotations.create' in perms
        assert 'projects.create' not in perms
        assert 'tasks.delete' not in perms
        assert 'annotations.delete' not in perms

    def test_reviewer_can_delete_annotations(self):
        reviewer = get_org_permissions(self.org, ROLE_REVIEWER)
        annotator = get_org_permissions(self.org, ROLE_ANNOTATOR)
        assert 'annotations.delete' in reviewer
        assert 'annotations.delete' not in annotator

    def test_manager_cannot_change_organization(self):
        perms = get_org_permissions(self.org, ROLE_MANAGER)
        assert 'organizations.change' not in perms
        assert 'organizations.delete' not in perms
        assert 'projects.change' in perms
        assert 'projects.view' not in perms

    def test_admin_gets_everything(self):
        assert 'organizations.change' in get_org_permissions(self.org, ROLE_ADMIN)

    def test_custom_matrix_overrides_defaults(self):
        RolePermission.objects.create(organization=self.org, role=ROLE_ANNOTATOR, permissions=['projects.view'])
        assert get_org_permissions(self.org, ROLE_ANNOTATOR) == {'projects.view'}


class TestEnginePrecedence:
    def setup_method(self):
        self.org = OrganizationFactory()
        self.project = ProjectFactory(organization=self.org)

    def test_rbac_disabled_grants_everything_to_authenticated(self, settings):
        settings.RBAC_ENABLED = False
        annotator = _member_with_role(self.org, ROLE_ANNOTATOR)
        assert user_has_perm(annotator, 'projects.delete', self.project)

    def test_anonymous_never_allowed(self, settings):
        settings.RBAC_ENABLED = False
        assert not user_has_perm(None, 'projects.view')

    def test_org_matrix_applies_to_project_objects(self, settings):
        settings.RBAC_ENABLED = True
        annotator = _member_with_role(self.org, ROLE_ANNOTATOR)
        self.project.add_collaborator(annotator)
        assert user_has_perm(annotator, 'projects.view', self.project)
        assert not user_has_perm(annotator, 'projects.change', self.project)

    def test_non_member_cannot_access_project(self, settings):
        settings.RBAC_ENABLED = True
        annotator = _member_with_role(self.org, ROLE_ANNOTATOR)
        assert not user_has_perm(annotator, 'projects.view', self.project)
        assert not user_has_perm(annotator, 'tasks.view', self.project)

    def test_non_member_manager_cannot_access_others_projects(self, settings):
        settings.RBAC_ENABLED = True
        manager = _member_with_role(self.org, ROLE_MANAGER)
        assert not user_has_perm(manager, 'projects.view', self.project)
        assert not user_has_perm(manager, 'projects.change', self.project)

    def test_project_creator_keeps_access(self, settings):
        settings.RBAC_ENABLED = True
        manager = _member_with_role(self.org, ROLE_MANAGER)
        own = ProjectFactory(organization=self.org, created_by=manager)
        assert user_has_perm(manager, 'projects.view', own)
        assert user_has_perm(manager, 'projects.change', own)

    def test_role_override_beats_org_matrix(self, settings):
        settings.RBAC_ENABLED = True
        annotator = _member_with_role(self.org, ROLE_ANNOTATOR)
        ProjectRolePermission.objects.create(
            project=self.project, role=ROLE_ANNOTATOR, permissions=['projects.view', 'projects.change']
        )

        assert user_has_perm(annotator, 'projects.change', self.project)
        assert not user_has_perm(annotator, 'projects.delete', self.project)
        # other projects still follow the org matrix
        other = ProjectFactory(organization=self.org)
        assert not user_has_perm(annotator, 'projects.change', other)

    def test_user_override_beats_role_override_and_org_matrix(self, settings):
        settings.RBAC_ENABLED = True
        reviewer = _member_with_role(self.org, ROLE_REVIEWER)
        ProjectRolePermission.objects.create(project=self.project, role=ROLE_REVIEWER, permissions=['projects.view'])
        ProjectUserPermission.objects.create(
            project=self.project, user=reviewer, permissions=['projects.view', 'projects.delete']
        )

        assert user_has_perm(reviewer, 'projects.delete', self.project)
        assert not user_has_perm(reviewer, 'projects.change', self.project)

    def test_task_objects_resolve_to_their_project(self, settings):
        from tasks.tests.factories import TaskFactory

        settings.RBAC_ENABLED = True
        annotator = _member_with_role(self.org, ROLE_ANNOTATOR)
        self.project.add_collaborator(annotator)
        task = TaskFactory(project=self.project)

        assert user_has_perm(annotator, 'tasks.view', task)
        assert not user_has_perm(annotator, 'tasks.delete', task)

    def test_owner_full_access(self, settings):
        settings.RBAC_ENABLED = True
        owner = self.org.created_by
        assert user_has_perm(owner, 'projects.delete', self.project)
        assert 'organizations.delete' in effective_permissions(owner)


class TestProjectVisibilityFilter:
    def setup_method(self):
        self.org = OrganizationFactory()
        self.project_a = ProjectFactory(organization=self.org)
        self.project_b = ProjectFactory(organization=self.org)

    def test_flag_off_changes_nothing(self, settings):
        settings.RBAC_ENABLED = True
        settings.RBAC_RESTRICT_PROJECT_VISIBILITY = False
        annotator = _member_with_role(self.org, ROLE_ANNOTATOR)
        visible = filter_projects_visible(annotator, self.org.projects.all())
        assert set(visible.values_list('id', flat=True)) == {self.project_a.id, self.project_b.id}

    def test_annotator_sees_only_member_projects(self, settings):
        settings.RBAC_ENABLED = True
        settings.RBAC_RESTRICT_PROJECT_VISIBILITY = True
        annotator = _member_with_role(self.org, ROLE_ANNOTATOR)
        self.project_a.add_collaborator(annotator)

        visible = filter_projects_visible(annotator, self.org.projects.all())
        assert set(visible.values_list('id', flat=True)) == {self.project_a.id}

    def test_user_override_grants_visibility(self, settings):
        settings.RBAC_ENABLED = True
        settings.RBAC_RESTRICT_PROJECT_VISIBILITY = True
        annotator = _member_with_role(self.org, ROLE_ANNOTATOR)
        ProjectUserPermission.objects.create(project=self.project_b, user=annotator, permissions=['projects.view'])

        visible = filter_projects_visible(annotator, self.org.projects.all())
        assert set(visible.values_list('id', flat=True)) == {self.project_b.id}

    def test_admin_sees_everything(self, settings):
        settings.RBAC_ENABLED = True
        settings.RBAC_RESTRICT_PROJECT_VISIBILITY = True
        admin = _member_with_role(self.org, ROLE_ADMIN)
        visible = filter_projects_visible(admin, self.org.projects.all())
        assert visible.count() == 2

    def test_restriction_on_by_default(self, settings):
        settings.RBAC_ENABLED = True
        annotator = _member_with_role(self.org, ROLE_ANNOTATOR)
        visible = filter_projects_visible(annotator, self.org.projects.all())
        assert visible.count() == 0

    def test_org_matrix_projects_view_grants_everything(self, settings):
        settings.RBAC_ENABLED = True
        settings.RBAC_RESTRICT_PROJECT_VISIBILITY = True
        annotator = _member_with_role(self.org, ROLE_ANNOTATOR)
        RolePermission.objects.create(organization=self.org, role=ROLE_ANNOTATOR, permissions=['projects.view'])

        visible = filter_projects_visible(annotator, self.org.projects.all())
        assert set(visible.values_list('id', flat=True)) == {self.project_a.id, self.project_b.id}
        assert user_has_perm(annotator, 'projects.view', self.project_a)

    def test_manager_sees_only_created_and_member_projects(self, settings):
        settings.RBAC_ENABLED = True
        settings.RBAC_RESTRICT_PROJECT_VISIBILITY = True
        manager = _member_with_role(self.org, ROLE_MANAGER)
        own = ProjectFactory(organization=self.org, created_by=manager)
        self.project_a.add_collaborator(manager)

        visible = filter_projects_visible(manager, self.org.projects.all())
        assert set(visible.values_list('id', flat=True)) == {self.project_a.id, own.id}
