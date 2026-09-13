---
# Slug-style path for the docs site; adjust to your docs build if needed.
title: LDAP authentication and RBAC
tag: administration
tier:
dtype: guide
---

# LDAP authentication and RBAC

Label Studio (this build) supports authenticating users against an LDAP directory
and role-based access control (RBAC) with per-project permission overrides.

Both features are independent and enabled by environment variables.

## LDAP authentication

Set the following environment variables and restart Label Studio:

```bash
AUTH_LDAP_ENABLED=1
AUTH_LDAP_SERVER_URI=ldaps://ldap.example.com
AUTH_LDAP_START_TLS=1

# Option A — simple bind (authenticate as uid=<login>,ou=people,...)
AUTH_LDAP_USER_DN_TEMPLATE=uid=%(user)s,ou=people,dc=example,dc=com

# Option B — search bind (service account looks users up first)
AUTH_LDAP_BIND_DN=cn=svc-labelstudio,ou=services,dc=example,dc=com
AUTH_LDAP_BIND_PASSWORD=********
AUTH_LDAP_USER_SEARCH_BASE=ou=people,dc=example,dc=com
AUTH_LDAP_USER_SEARCH_FILTER=(sAMAccountName=%(user)s)
```

### User provisioning

- The first time someone signs in, an account is created automatically with an
  **unusable local password** and they join the default organization with the role
  from `AUTH_LDAP_DEFAULT_ROLE` (default `AN`, Annotator).
- `mail` is used as the account email. If the directory entry has no `mail`
  attribute, a synthetic address `<login>@AUTH_LDAP_DEFAULT_EMAIL_DOMAIN`
  (default `ldap.local`) is used.
- Names are synced from `givenName` / `sn` on every login
  (`AUTH_LDAP_USER_ATTR_MAP_*` to override).
- Local (database) accounts keep working for fallback administration — LDAP is
  tried first, then the regular database backend.
- With LDAP on, the login form asks for a **username** instead of an email
  (`USE_USERNAME_FOR_LOGIN=1`).

Roles are assigned manually (see below); there is no LDAP group→role mapping.

## RBAC

Enable with:

```bash
RBAC_ENABLED=1
# optional: disable project visibility restriction (on by default)
# RBAC_RESTRICT_PROJECT_VISIBILITY=0
```

When `RBAC_ENABLED=0` (default), behavior is unchanged from stock open-source
Label Studio: every organization member can access everything.

### Roles

| Code | Role | Default capabilities |
|------|------|----------------------|
| OW | Owner | Everything. Derived from the organization creator; cannot be assigned. |
| AD | Admin | Everything (can manage roles, members, and all projects). |
| MA | Manager | Everything except editing organization settings/role matrices and org-wide "see all projects". |
| RE | Reviewer | Annotator permissions + delete annotations, change tasks. |
| AN | Annotator | Work on tasks of accessible projects: create/view/change annotations and views. |

Only **Admin** and the **Owner** see every project by default. All other roles
see only projects they created, are team members of, or were granted via
per-project overrides.

### Permission resolution

For an action on a project (or its tasks/annotations):

1. **User override** — per-project access for that specific user
2. **Role override** — per-project access for the user's role
3. **Project access gate** — without org-wide `projects.view` the user must
   belong to the project team (creator or member); membership implies
   `projects.view`
4. **Organization role matrix** — the role's org-wide permissions
5. Otherwise **deny**

The Owner role always has full access.

### Administering RBAC

Web UI:

- **Organization → People** — view/change each member's role
- **Organization → Roles** — edit each role's permission matrix (with reset to defaults)
- **Project → Settings → Access** — per-project role and user permission overrides
  ("Customize for this project" per role, plus per-user access entries)

REST API:

| Endpoint | Purpose |
|----------|---------|
| `GET /api/rbac/roles/` | Roles with effective permissions |
| `PUT /api/rbac/roles/{role}/permissions/` | Replace a role's org-wide permissions |
| `DELETE /api/rbac/roles/{role}/permissions/` | Reset a role to defaults |
| `GET/PATCH /api/rbac/members/{user_pk}/role/` | Read/change a member's role |
| `GET/PUT /api/rbac/projects/{pk}/permissions/` | Per-project overrides (`null` = inherit) |

Example — let annotators rename one specific project:

```bash
curl -X PUT /api/rbac/projects/42/permissions/ \
  -H 'Authorization: Token <token>' -H 'Content-Type: application/json' \
  -d '{"roles": {"AN": ["projects.view", "projects.change", "tasks.view", "annotations.create"]}}'
```

### Notes

- `GET /api/current-user/whoami` returns the caller's **effective permissions**,
  which the web UI uses to show/hide actions.
- Data Manager bulk actions check the same permission codes
  (e.g. deleting tasks requires `tasks.delete`).
- `RBAC_RESTRICT_PROJECT_VISIBILITY` (default **on**) limits non-admin roles to
  projects they created, are members of, or have explicit per-project access to.
  Admins, the owner, and any role whose org matrix grants `projects.view`
  always see every project. Set it to `0` to disable the restriction.
