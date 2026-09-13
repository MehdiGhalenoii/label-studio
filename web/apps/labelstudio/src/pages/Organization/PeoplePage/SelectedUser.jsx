import { format } from "date-fns";
import { NavLink } from "react-router-dom";
import { IconCross } from "@humansignal/icons";
import { Button, Select, Userpic, useToast } from "@humansignal/ui";
import { useCallback, useState } from "react";
import { useAuth } from "@humansignal/core/providers/AuthProvider";
import { cn } from "../../../utils/bem";
import { useAPI } from "../../../providers/ApiProvider";
import "./SelectedUser.prefix.css";

const ROLE_OPTIONS = [
  { value: "OW", label: "Owner", disabled: true },
  { value: "AD", label: "Admin" },
  { value: "MA", label: "Manager" },
  { value: "RE", label: "Reviewer" },
  { value: "AN", label: "Annotator" },
];

const ROLE_TITLES = Object.fromEntries(ROLE_OPTIONS.map(({ value, label }) => [value, label]));

const UserProjectsLinks = ({ projects }) => {
  return (
    <div className={cn("user-info").elem("links-list").toClassName()}>
      {projects.map((project) => (
        <NavLink
          className={cn("user-info").elem("project-link").toClassName()}
          key={`project-${project.id}`}
          to={`/projects/${project.id}`}
          data-external
        >
          {project.title}
        </NavLink>
      ))}
    </div>
  );
};

export const SelectedUser = ({ user, onClose, onRoleChanged }) => {
  const api = useAPI();
  const toast = useToast();
  const { permissions } = useAuth();
  const canManage = permissions.can("organizations.change");
  const [role, setRole] = useState(user.role ?? "AN");
  const [saving, setSaving] = useState(false);

  const isOwner = (user.role ?? "AN") === "OW";
  const fullName = [user.first_name, user.last_name]
    .filter((n) => !!n)
    .join(" ")
    .trim();

  const saveRole = useCallback(async () => {
    setSaving(true);
    try {
      // callApi returns null instead of throwing when the request fails
      const result = await api.callApi("rbacUpdateMemberRole", {
        params: { userPk: user.id },
        body: { role },
      });
      if (!result) {
        toast.show({ message: "Couldn't update the role", type: "error" });
        return;
      }
      toast.show({ message: `Role updated to ${ROLE_TITLES[role]}` });
      onRoleChanged?.(user.id, role);
    } finally {
      setSaving(false);
    }
  }, [api, role, user.id, toast, onRoleChanged]);

  return (
    <div className={cn("user-info").toClassName()}>
      <Button
        look="string"
        onClick={onClose}
        className="absolute top-[20px] right-[24px]"
        aria-label="Close user details"
      >
        <IconCross />
      </Button>

      <div className={cn("user-info").elem("header").toClassName()}>
        <Userpic user={user} style={{ width: 64, height: 64, fontSize: 28 }} />
        <div className={cn("user-info").elem("info-wrapper").toClassName()}>
          {fullName && <div className={cn("user-info").elem("full-name").toClassName()}>{fullName}</div>}
          <p className={cn("user-info").elem("email").toClassName()}>{user.email}</p>
        </div>
      </div>

      <div className={cn("user-info").elem("section").toClassName()}>
        <div className={cn("user-info").elem("section-title").toClassName()}>Role</div>
        {isOwner || !canManage ? (
          <p className={cn("user-info").elem("email").toClassName()}>{ROLE_TITLES[user.role ?? "AN"]}</p>
        ) : (
          <div className="flex flex-col gap-tight">
            <Select value={role} options={ROLE_OPTIONS} onChange={(value) => setRole(value)} />
            <div className="flex justify-end">
              <Button onClick={saveRole} disabled={role === user.role} waiting={saving} aria-label="Save role">
                Save Changes
              </Button>
            </div>
          </div>
        )}
      </div>

      {user.phone && (
        <div className={cn("user-info").elem("section").toClassName()}>
          <a href={`tel:${user.phone}`}>{user.phone}</a>
        </div>
      )}

      {!!user.created_projects.length && (
        <div className={cn("user-info").elem("section").toClassName()}>
          <div className={cn("user-info").elem("section-title").toClassName()}>Created Projects</div>

          <UserProjectsLinks projects={user.created_projects} />
        </div>
      )}

      {!!user.contributed_to_projects.length && (
        <div className={cn("user-info").elem("section").toClassName()}>
          <div className={cn("user-info").elem("section-title").toClassName()}>Contributed to</div>

          <UserProjectsLinks projects={user.contributed_to_projects} />
        </div>
      )}

      <p className={cn("user-info").elem("last-active").toClassName()}>
        Last activity on: {format(new Date(user.last_activity), "dd MMM yyyy, KK:mm a")}
      </p>
    </div>
  );
};
