import { Button, Typography, useToast } from "@humansignal/ui";
import { useCallback, useEffect, useState } from "react";
import { useUpdatePageTitle } from "@humansignal/core";
import { useAuth } from "@humansignal/core/providers/AuthProvider";
import { PermissionChecklist } from "../../../components/PermissionChecklist/PermissionChecklist";
import { useAPI } from "../../../providers/ApiProvider";

type RoleEntry = {
  role: string;
  title: string;
  permissions: string[];
  source: "default" | "custom";
  editable: boolean;
};

type RolesResponse = {
  all_permissions: string[];
  roles: RoleEntry[];
};

const RoleCard = ({
  entry,
  allPermissions,
  canManage,
  onSaved,
}: {
  entry: RoleEntry;
  allPermissions: string[];
  canManage: boolean;
  onSaved: () => void;
}) => {
  const api = useAPI();
  const toast = useToast();
  const [permissions, setPermissions] = useState<string[]>(entry.permissions);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setPermissions(entry.permissions);
  }, [entry.permissions]);

  const dirty = JSON.stringify([...permissions].sort()) !== JSON.stringify([...entry.permissions].sort());

  const save = useCallback(async () => {
    setSaving(true);
    try {
      // callApi returns null instead of throwing when the request fails
      const result = await api.callApi("rbacUpdateRolePermissions", {
        params: { role: entry.role },
        body: { permissions },
      });
      if (!result) {
        toast.show({ message: `Couldn't save ${entry.title} permissions`, type: "error" });
        return;
      }
      toast.show({ message: `${entry.title} permissions saved` });
      onSaved();
    } finally {
      setSaving(false);
    }
  }, [api, entry.role, entry.title, permissions, toast, onSaved]);

  const reset = useCallback(async () => {
    setSaving(true);
    try {
      const result = await api.callApi("rbacResetRolePermissions", { params: { role: entry.role } });
      if (!result) {
        toast.show({ message: `Couldn't reset ${entry.title} permissions`, type: "error" });
        return;
      }
      toast.show({ message: `${entry.title} reset to defaults` });
      onSaved();
    } finally {
      setSaving(false);
    }
  }, [api, entry.role, entry.title, toast, onSaved]);

  return (
    <section className="flex flex-col gap-base rounded-default border border-neutral-border p-base">
      <header className="flex items-center justify-between gap-base">
        <div className="flex flex-col gap-tighter">
          <span className="text-title-small text-neutral-content">{entry.title}</span>
          <span className="text-body-smaller text-neutral-content-subtle">
            {entry.source === "custom" ? "Custom permissions" : "Default permissions"}
          </span>
        </div>
        {canManage && entry.editable && entry.source === "custom" && (
          <Button
            variant="neutral"
            look="outlined"
            onClick={reset}
            waiting={saving}
            aria-label={`Reset ${entry.title}`}
          >
            Reset
          </Button>
        )}
      </header>

      <PermissionChecklist
        allPermissions={allPermissions}
        selected={permissions}
        onChange={setPermissions}
        disabled={!canManage || !entry.editable}
      />

      {canManage && entry.editable && (
        <footer className="flex justify-end">
          <Button onClick={save} disabled={!dirty} waiting={saving} aria-label={`Save ${entry.title} permissions`}>
            Save Changes
          </Button>
        </footer>
      )}
    </section>
  );
};

export const RolesPage = () => {
  const api = useAPI();
  const { permissions } = useAuth();
  const [data, setData] = useState<RolesResponse>();

  useUpdatePageTitle("Roles");

  const canManage = permissions.can("organizations.change");

  const fetchRoles = useCallback(async () => {
    const response = await api.callApi("rbacRoles");
    if (response) setData(response);
  }, [api]);

  useEffect(() => {
    fetchRoles();
  }, [fetchRoles]);

  if (!data) return null;

  return (
    <div className="flex flex-col gap-wide p-wide">
      <div className="flex flex-col gap-tight">
        <h1 className="text-title-medium text-neutral-content">Roles and permissions</h1>
        <Typography size="small" className="text-neutral-content-subtle">
          Choose what each role can do across your organization. Project-level access can override these on a project's
          Settings page.
        </Typography>
      </div>
      <div className="flex flex-col gap-wide">
        {data.roles.map((entry) => (
          <RoleCard
            key={entry.role}
            entry={entry}
            allPermissions={data.all_permissions}
            canManage={canManage}
            onSaved={fetchRoles}
          />
        ))}
      </div>
    </div>
  );
};

RolesPage.title = "Roles";
RolesPage.path = "/roles";
