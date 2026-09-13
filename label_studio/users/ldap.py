"""LDAP authentication for Label Studio.

Activated by setting AUTH_LDAP_ENABLED=1 (plus AUTH_LDAP_SERVER_URI and either
AUTH_LDAP_BIND_DN/AUTH_LDAP_USER_SEARCH_BASE or AUTH_LDAP_USER_DN_TEMPLATE).
Users are provisioned on first login and joined to the default organization
with the role from AUTH_LDAP_DEFAULT_ROLE. Local (database) accounts keep
working through ModelBackend.
"""

import logging

from django.conf import settings

try:
    from django_auth_ldap.backend import LDAPBackend as _BaseLDAPBackend
except ImportError:  # pragma: no cover - dependency is always installed
    _BaseLDAPBackend = object

logger = logging.getLogger(__name__)


class LDAPBackend(_BaseLDAPBackend):
    """LDAP backend with Label Studio user provisioning semantics."""

    def authenticate(self, request=None, username=None, password=None, **kwargs):
        if username is None:
            # the login form field is named "email" even for username logins
            username = kwargs.get('email')
        if not username or password == '':
            return None

        user = super().authenticate(request, username=username, password=password)
        if user is not None and user.is_active:
            try:
                self.ensure_organization_membership(user)
            except Exception:
                logger.exception('Failed to sync organization membership for LDAP user %s', user)

        return user

    def get_or_build_user(self, username, ldap_user):
        from users.models import User

        email = self.resolve_email(username, ldap_user)
        username = (username or '').strip()

        user = User.objects.filter(email__iexact=email).first()
        if user is None and username:
            user = User.objects.filter(username__iexact=username).first()

        if user is None:
            user = User(email=email, username=username or email)
            user.set_unusable_password()
            built = True
        else:
            built = False

        return user, built

    @staticmethod
    def resolve_email(username, ldap_user):
        """Derive the user email from LDAP attributes, with a deterministic fallback."""
        email_attr = settings.AUTH_LDAP_USER_ATTR_MAP.get('email', 'mail')
        attrs = getattr(ldap_user, 'attrs', None) or {}
        values = attrs.get(email_attr) or attrs.get(email_attr.lower()) or attrs.get(email_attr.upper()) or []
        if values and values[0]:
            return values[0].strip().lower()

        domain = settings.AUTH_LDAP_DEFAULT_EMAIL_DOMAIN
        return '{}@{}'.format((username or 'user').strip().lower(), domain)

    @staticmethod
    def ensure_organization_membership(user):
        """Every LDAP user must land in an organization: the single default one, or a new one."""
        from organizations.models import Organization, OrganizationMember

        if OrganizationMember.objects.filter(user=user, deleted_at__isnull=True).exists():
            if user.active_organization_id is None:
                user.active_organization = user.organizations.filter(
                    organizationmember__deleted_at__isnull=True
                ).first()
                user.save(update_fields=['active_organization'])
            return

        if Organization.objects.exists():
            organization = Organization.objects.first()
            member = organization.add_user(user, role=settings.AUTH_LDAP_DEFAULT_ROLE)
            if member is None:  # user already a member (soft-deleted row resurrected by add_user guard)
                return
        else:
            organization = Organization.create_organization(created_by=user, title='Label Studio')

        if user.active_organization_id is None:
            user.active_organization = organization
            user.save(update_fields=['active_organization'])
