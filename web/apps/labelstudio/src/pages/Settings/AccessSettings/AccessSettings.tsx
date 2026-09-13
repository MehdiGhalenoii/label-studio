import { Button, Select, Typography, useToast } from "@humansignal/ui";
import { useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useUpdatePageTitle, createTitleFromSegments } from "@humansignal/core";
import { useAuth } from "@humansignal/core/providers/AuthProvider";
import { Checkbox } from "@humansignal/ui";
import { PermissionChecklist } from "../../../components/PermissionChecklist/PermissionChecklist";
import { ProjectContext } from "../../../providers/ProjectProvider";
import { useAPI } from "../../../providers/ApiProvider";

type RoleEntry = { role: string; title: string; permissions: string[] };

type ProjectPermissionsResponse = {
  all_permissions: string[];
  role_titles: Record<string, string>;
  roles: Record<string, string[]>;
  users: { user: number; permissions: string[] }[];
};

type MemberRow = { id: number; user: { id: number; email: string; first_name: string; last_name: string } };

const ASSIGNABLE_ROLES = ["AD", "MA", "RE", "AN"];

const memberLabel = ({ user }: MemberRow) => [user.first_name, user.last_name].filter(Boolean).join(" ") || user.email;

const RoleOverrideCard = ({
  role,
  title,
  allPermissions,
  inherited,
  override,
  canManage,
  onChange,
}: {
  role: string;
  title: string;
  allPermissions: string[];
  inherited: string[];
  override: string[] | null;
  canManage: boolean;
  onChange: (permissions: string[] | null) => void;
}) => {
  const customized = override !== null;
  const selected = override ?? inherited;

  return (
    <section className="flex flex-col gap-base rounded-default border border-neutral-border p-base">
      <div className="flex items-center justify-between gap-base">
        <span className="text-title-small text-neutral-content">{title}</span>
        <Checkbox
          checked={customized}
          disabled={!canManage}
          onChange={() => onChange(customized ? null : [...inherited])}
        >
          <span className="text-label-medium text-neutral-content">Customize for this project</span>
        </Checkbox>
      </div>

      {customized ? (
        <PermissionChecklist
          allPermissions={allPermissions}
          selected={selected}
          onChange={onChange}
          disabled={!canManage}
        />
      ) : (
        <Typography size="small" className="text-neutral-content-subtle">
          Inherits the organization-wide {title} permissions.
        </Typography>
      )}
    </section>
  );
};

export const AccessSettings = () => {
  const api = useAPI();
  const toast = useToast();
  const { project } = useContext(ProjectContext);
  const { user, permissions } = useAuth();
  const canManage = permissions.can("projects.change");
  const organizationPk = user?.active_organization ?? 1;

  const [projectPermissions, setProjectPermissions] = useState<ProjectPermissionsResponse>();
  const [orgRoles, setOrgRoles] = useState<RoleEntry[]>();
  const [members, setMembers] = useState<MemberRow[]>([]);
  const [rolesState, setRolesState] = useState<Record<string, string[] | null>>({});
  const [usersState, setUsersState] = useState<{ user: number; permissions: string[] }[]>([]);
  const [pickerUser, setPickerUser] = useState<string>();
  const [saving, setSaving] = useState(false);

  useUpdatePageTitle(createTitleFromSegments([project?.title, "Access Settings"]));

  const fetchData = useCallback(async () => {
    if (!project?.id) return;
    const [permResponse, rolesResponse, membersResponse] = await Promise.all([
      api.callApi("rbacProjectPermissions", { params: { pk: project.id } }),
      api.callApi("rbacRoles"),
      api.callApi("memberships", { params: { pk: organizationPk, page: 1, page_size: 1000 } }),
    ]);
    if (permResponse) {
      setProjectPermissions(permResponse);
      setRolesState(permResponse.roles ?? {});
      setUsersState(permResponse.users ?? []);
    }
    if (rolesResponse) setOrgRoles(rolesResponse.roles ?? []);
    if (membersResponse?.results) setMembers(membersResponse.results);
  }, [api, project?.id, organizationPk]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const memberById = useMemo(() => new Map(members.map((row) => [String(row.user.id), row])), [members]);

  const dirty = useMemo(() => {
    if (!projectPermissions) return false;
    const savedRoles = projectPermissions.roles ?? {};
    const savedUsers = projectPermissions.users ?? [];
    return (
      JSON.stringify(savedRoles) !== JSON.stringify(rolesState) ||
      JSON.stringify(savedUsers) !== JSON.stringify(usersState)
    );
  }, [projectPermissions, rolesState, usersState]);

  const save = useCallback(async () => {
    if (!project?.id) return;
    setSaving(true);
    try {
      // callApi returns null instead of throwing when the request fails
      const result = await api.callApi("rbacUpdateProjectPermissions", {
        params: { pk: project.id },
        body: { roles: rolesState, users: usersState },
      });
      if (!result) {
        toast.show({ message: "Couldn't save project access settings", type: "error" });
        return;
      }
      toast.show({ message: "Project access settings saved" });
      await fetchData();
    } finally {
      setSaving(false);
    }
  }, [api, project?.id, rolesState, usersState, toast, fetchData]);

  const addOverride = useCallback(() => {
    if (!pickerUser || !projectPermissions) return;
    if (usersState.some((entry) => String(entry.user) === pickerUser)) return;
    setUsersState([...usersState, { user: Number(pickerUser), permissions: ["projects.view"] }]);
    setPickerUser(undefined);
  }, [pickerUser, usersState, projectPermissions]);

  if (!projectPermissions || !orgRoles) return null;

  const pickerOptions = members
    .filter((row) => !usersState.some((entry) => entry.user === row.user.id))
    .map((row) => ({ value: String(row.user.id), label: memberLabel(row) }));

  return (
    <div className="flex flex-col gap-wide p-wide">
      <div className="flex flex-col gap-tight">
        <h1 className="text-title-medium text-neutral-content">Access</h1>
        <Typography size="small" className="text-neutral-content-subtle">
          Control who can view, edit, add, and delete this project and its contents. User access overrides role access.
        </Typography>
      </div>

      <div className="flex flex-col gap-wide">
        {ASSIGNABLE_ROLES.map((role) => {
          const orgRole = orgRoles.find((entry) => entry.role === role);

          return (
            <RoleOverrideCard
              key={role}
              role={role}
              title={projectPermissions.role_titles?.[role] ?? orgRole?.title ?? role}
              allPermissions={projectPermissions.all_permissions}
              inherited={orgRole?.permissions ?? []}
              override={role in rolesState ? rolesState[role] : null}
              canManage={canManage}
              onChange={(value) => setRolesState((current) => ({ ...current, [role]: value }))}
            />
          );
        })}
      </div>

      <section className="flex flex-col gap-base rounded-default border border-neutral-border p-base">
        <span className="text-title-small text-neutral-content">User access</span>
        <Typography size="small" className="text-neutral-content-subtle">
          Give specific people access that differs from their role. Removing an entry returns them to their role's
          access.
        </Typography>

        <div className="flex flex-col gap-base">
          {usersState.map((entry, index) => {
            const member = memberById.get(String(entry.user));

            return (
              <div
                key={`user-${entry.user}`}
                className="flex flex-col gap-tight rounded-default bg-neutral-background p-tight"
              >
                <div className="flex items-center justify-between gap-base">
                  <span className="text-label-medium text-neutral-content">
                    {member ? memberLabel(member) : `User ${entry.user}`}
                  </span>
                  {canManage && (
                    <Button
                      variant="neutral"
                      look="outlined"
                      onClick={() => setUsersState((current) => current.filter((_, i) => i !== index))}
                      aria-label="Remove user access"
                    >
                      Remove
                    </Button>
                  )}
                </div>
                <PermissionChecklist
                  allPermissions={projectPermissions.all_permissions}
                  selected={entry.permissions}
                  onChange={(selected) =>
                    setUsersState((current) =>
                      current.map((row, i) => (i === index ? { ...row, permissions: selected } : row)),
                    )
                  }
                  disabled={!canManage}
                />
              </div>
            );
          })}
        </div>

        {canManage && (
          <div className="flex items-end justify-between gap-base">
            <div className="flex-1">
              <Select
                value={pickerUser}
                options={pickerOptions}
                onChange={(value) => setPickerUser(value)}
                placeholder="Choose a member"
              />
            </div>
            <Button
              variant="neutral"
              look="outlined"
              onClick={addOverride}
              disabled={!pickerUser}
              aria-label="Add user access"
            >
              Add User
            </Button>
          </div>
        )}
      </section>

      {canManage && (
        <footer className="flex justify-end">
          <Button onClick={save} disabled={!dirty} waiting={saving} aria-label="Save access settings">
            Save Changes
          </Button>
        </footer>
      )}
    </div>
  );
};

AccessSettings.title = "Access";
AccessSettings.path = "/access";
