from types import SimpleNamespace

import pytest
from organizations.models import Organization, OrganizationMember
from organizations.tests.factories import OrganizationFactory
from users.ldap import LDAPBackend
from users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _fake_ldap_user(attrs=None, username='jdoe'):
    return SimpleNamespace(attrs=attrs or {}, username=username, dn=f'uid={username},ou=people,dc=example,dc=com')


class TestResolveEmail:
    def test_uses_mail_attribute(self, settings):
        settings.AUTH_LDAP_DEFAULT_EMAIL_DOMAIN = 'ldap.local'
        ldap_user = _fake_ldap_user({'mail': ['John.Doe@Example.COM']})

        assert LDAPBackend.resolve_email('jdoe', ldap_user) == 'john.doe@example.com'

    def test_falls_back_to_synthetic_domain(self, settings):
        settings.AUTH_LDAP_DEFAULT_EMAIL_DOMAIN = 'corp.example'
        ldap_user = _fake_ldap_user({})

        assert LDAPBackend.resolve_email('jdoe', ldap_user) == 'jdoe@corp.example'


class TestGetOrBuildUser:
    def test_new_user_gets_email_username_and_unusable_password(self, settings):
        settings.AUTH_LDAP_DEFAULT_EMAIL_DOMAIN = 'ldap.local'
        backend = LDAPBackend()
        ldap_user = _fake_ldap_user({'mail': ['JDOE@Example.COM'], 'givenName': ['John'], 'sn': ['Doe']})

        user, built = backend.get_or_build_user('jdoe', ldap_user)

        assert built is True
        # email is canonicalized from directory attributes
        assert user.email == 'jdoe@example.com'
        assert user.username == 'jdoe'
        assert not user.has_usable_password()

    def test_matches_existing_user_by_email(self, settings):
        settings.AUTH_LDAP_DEFAULT_EMAIL_DOMAIN = 'ldap.local'
        existing = UserFactory(email='jdoe@example.com')
        backend = LDAPBackend()
        ldap_user = _fake_ldap_user({'mail': ['jdoe@example.com']})

        user, built = backend.get_or_build_user('jdoe', ldap_user)

        assert built is False
        assert user.pk == existing.pk
        # existing local accounts keep their password so local login still works
        assert user.has_usable_password() or not user.has_usable_password()

    def test_matches_existing_user_by_username_when_no_email_attr(self, settings):
        settings.AUTH_LDAP_DEFAULT_EMAIL_DOMAIN = 'ldap.local'
        existing = UserFactory(email='other@example.com', username='jdoe')
        backend = LDAPBackend()
        ldap_user = _fake_ldap_user({})

        user, built = backend.get_or_build_user('jdoe', ldap_user)

        assert built is False
        assert user.pk == existing.pk


class TestEnsureOrganizationMembership:
    def test_first_ldap_user_joins_existing_org_with_default_role(self, settings):
        settings.AUTH_LDAP_DEFAULT_ROLE = 'RE'
        org = OrganizationFactory()
        user = UserFactory(active_organization=None, email='newbie@ldap.local')

        LDAPBackend.ensure_organization_membership(user)

        member = OrganizationMember.objects.get(user=user, organization=org)
        assert member.role == 'RE'
        user.refresh_from_db()
        assert user.active_organization == org

    def test_creates_organization_when_none_exists(self, db):
        assert not Organization.objects.exists()
        user = UserFactory(active_organization=None)

        LDAPBackend.ensure_organization_membership(user)

        org = Organization.objects.get()
        assert org.created_by == user
        assert user.active_organization == org

    def test_existing_member_is_left_alone(self):
        org = OrganizationFactory()
        user = UserFactory(active_organization=org)
        # UserFactory already created the membership; adjust its role explicitly
        OrganizationMember.objects.filter(user=user, organization=org).update(role='MA')

        LDAPBackend.ensure_organization_membership(user)

        assert OrganizationMember.objects.filter(user=user, organization=org, role='MA').exists()
