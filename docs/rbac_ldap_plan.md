# Plan: LDAP Auth + Per-Project RBAC for Label Studio (Community fork)

> Implementation complete: backend (Phases 1–3), admin web UI (Phase 4), tests, lint and docs (Phase 5).

## Decisions (confirmed with maintainer)

- LDAP + local password fallback (`ModelBackend` kept for local/admin accounts)
- Fixed roles: **Owner, Admin, Manager, Reviewer, Annotator** (codes OW/AD/MA/RE/AN, matching `OrganizationRoleEnum` in core/settings/base.py)
- No LDAP group→role mapping — roles assigned manually
- Permission matrix covers **project CRUD + tasks/annotations CRUD inside it**
- Precedence per project: **user override → project-role override → org role default → deny**
- Admin surface: REST API **and** admin web UI
- Safe rollout behind feature flags (`RBAC_ENABLED`, `RBAC_RESTRICT_PROJECT_VISIBILITY`)

## Phase 1 — LDAP authentication

| Step | Work | Status |
|---|---|---|
| 1.1 | Add `django-auth-ldap` to pyproject.toml | Done |
| 1.2 | Env-driven settings in core/settings/base.py: `AUTH_LDAP_ENABLED`, `AUTH_LDAP_SERVER_URI`, `AUTH_LDAP_BIND_DN/PASSWORD`, `AUTH_LDAP_USER_DN_TEMPLATE` or `AUTH_LDAP_USER_SEARCH_BASE`+`FILTER`, `AUTH_LDAP_USER_ATTR_MAP_*`, `AUTH_LDAP_START_TLS`, `AUTH_LDAP_DEFAULT_ROLE`, `AUTH_LDAP_DEFAULT_EMAIL_DOMAIN` | Done |
| 1.3 | `users/ldap.py`: `LDAPBackend` — populate fields, fallback email `<uid>@<domain>`, first-login provisioning via `Organization.add_user()` + default role; new LDAP users get unusable local password | Done |
| 1.4 | Prepend backend to `AUTHENTICATION_BACKENDS` when enabled; `USE_USERNAME_FOR_LOGIN` honored by LoginForm; login view no longer hardcodes `backend=` | Done |
| 1.5 | Tests with fake LDAP user objects (provisioning, email resolution, membership sync) | Done (unit level) |

Not included (explicitly declined): LDAP group→role auto-mapping, user mirroring/deactivation.

## Phase 2 — RBAC core (org level)

| Step | Work | Status |
|---|---|---|
| 2.1 | New `rbac` app: `RolePermission(organization, role, permissions JSON)`; shipped default matrices (Owner=all, Admin=all, Manager=all minus org change/delete/create, Reviewer=Annotator+annotations.delete+tasks.change, Annotator=view+annotate) | Done |
| 2.2 | `OrganizationMember.role` field (default AN; owner derived from `organization.created_by`) | Done (migration 0007) |
| 2.3 | Replace `is_authenticated` rules predicates in core/permissions.py with engine-backed predicates (`rbac/engine.py: user_has_perm`); degrades to old behavior when `RBAC_ENABLED=0` | Done |
| 2.4 | Enforcement: new `rbac.permissions.RbacPermission` DRF class added to `DEFAULT_PERMISSION_CLASSES` — enforces the `permission_required` metadata already declared on API views; project list filtered by visibility flag | Done |
| 2.5 | WhoAmI returns effective permissions via engine | Done |
| 2.6 | REST API: `GET /api/rbac/roles/`, `PUT|DELETE /api/rbac/roles/<role>/permissions/`, `GET|PATCH /api/rbac/members/<user_pk>/role/` | Done |
| 2.7 | `role` field exposed on OrganizationMember list/detail serializers | Done |

## Phase 3 — Per-project configurable access

| Step | Work | Status |
|---|---|---|
| 3.1 | `ProjectRolePermission(project, role, permissions)` + `ProjectUserPermission(project, user, permissions)`; absent row = inherit | Done |
| 3.2 | Engine precedence: user-override → project-role-override → org matrix → deny; owner always full access | Done |
| 3.3 | Enforced on project CRUD, tasks/annotations viewsets, DM actions (via rules predicates) | Done |
| 3.4 | `RBAC_RESTRICT_PROJECT_VISIBILITY` flag (default on): non-admin roles see only created/member/overridden projects | Done |
| 3.5 | `GET|PUT /api/rbac/projects/<pk>/permissions/` (roles map + per-user list; null = inherit) | Done |

## Phase 4 — Admin web UI (complete)

- WhoAmI carries effective permissions; existing `useAuth().permissions.can(...)` gating consumes backend codenames directly
- Organization → **People**: role column in the member list + role editor in the user detail panel (`web/apps/labelstudio/src/pages/Organization/PeoplePage/`)
- Organization → **Roles**: per-role permission matrix editor with reset-to-defaults (`web/apps/labelstudio/src/pages/Organization/RolesPage/`)
- Project Settings → **Access** tab: per-role "Customize for this project" overrides + per-user access entries (`web/apps/labelstudio/src/pages/Settings/AccessSettings/`)
- Shared `PermissionChecklist` component (`web/apps/labelstudio/src/components/PermissionChecklist/`)
- API endpoints registered in `web/apps/labelstudio/src/config/ApiConfig.js`
- Rebuild the bundle for changes to appear in production: `cd web && bun install && bun run build`

## Phase 5 — Verification & docs (complete)

- [x] Engine + API + LDAP unit tests (`label_studio/rbac/tests/`, `label_studio/users/tests/test_ldap.py`) — 48 tests
- [x] Regression: users/organizations/projects/data_manager/tasks/core suites — 500+ tests green
- [x] Ruff + Biome + tsc on changed files
- [x] Docs page: `docs/source/guide/ldap_rbac.md`

## Environment variables

### LDAP
| Var | Default | Purpose |
|---|---|---|
| `AUTH_LDAP_ENABLED` | `0` | Turn LDAP on |
| `AUTH_LDAP_SERVER_URI` | — | e.g. `ldaps://ldap.example.com` |
| `AUTH_LDAP_BIND_DN` / `AUTH_LDAP_BIND_PASSWORD` | empty | Search-bind credentials |
| `AUTH_LDAP_USER_DN_TEMPLATE` | — | Simple bind, e.g. `uid=%(user)s,ou=people,dc=example,dc=com` |
| `AUTH_LDAP_USER_SEARCH_BASE` + `AUTH_LDAP_USER_SEARCH_FILTER` | `(sAMAccountName=%(user)s)` | Search-bind lookup |
| `AUTH_LDAP_USER_ATTR_MAP_FIRST_NAME/LAST_NAME/EMAIL` | givenName/sn/mail | Attribute mapping |
| `AUTH_LDAP_START_TLS` | `1` | StartTLS |
| `AUTH_LDAP_ALWAYS_UPDATE_USER` | `1` | Sync attrs each login |
| `AUTH_LDAP_DEFAULT_EMAIL_DOMAIN` | `ldap.local` | Fallback email domain |
| `AUTH_LDAP_DEFAULT_ROLE` | `AN` | Role for LDAP-provisioned users |
| `USE_USERNAME_FOR_LOGIN` | `1` when LDAP on | Login by username |

### RBAC
| Var | Default | Purpose |
|---|---|---|
| `RBAC_ENABLED` | `0` | Enforce role permissions (off = legacy allow-all) |
| `RBAC_RESTRICT_PROJECT_VISIBILITY` | `1` | Non-admin roles only see projects they created, are members of, or have per-project access to |

## Risks & mitigations

- **UI assumes full permissions** → `RBAC_ENABLED` defaults off; Phase 4 completes gating
- **Behavior change for annotators** (previously see/do everything) → staged rollout via flags
- **JSON portability** → permission-set lookups evaluated in Python (SQLite-compatible)
