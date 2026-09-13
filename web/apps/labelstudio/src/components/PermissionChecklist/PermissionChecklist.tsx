import { Checkbox } from "@humansignal/ui";
import { useMemo } from "react";

export type PermissionGroup = {
  key: string;
  title: string;
  permissions: { codename: string; label: string }[];
};

const prettify = (codename: string) => {
  const [, action] = codename.split(".");
  return action
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
};

export const groupPermissions = (allPermissions: string[]): PermissionGroup[] => {
  const groups = new Map<string, string[]>();

  for (const codename of allPermissions) {
    const [prefix] = codename.split(".");
    const key = prefix.replace(/_/g, " ");
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(codename);
  }

  return [...groups.entries()].map(([key, permissions]) => ({
    key,
    title: key.charAt(0).toUpperCase() + key.slice(1),
    permissions: permissions.map((codename) => ({ codename, label: prettify(codename) })),
  }));
};

type PermissionChecklistProps = {
  allPermissions: string[];
  selected: string[];
  onChange: (selected: string[]) => void;
  disabled?: boolean;
};

/**
 * Checkbox grid of permission codenames grouped by resource.
 * "Select all" toggles the whole group.
 */
export const PermissionChecklist = ({ allPermissions, selected, onChange, disabled }: PermissionChecklistProps) => {
  const groups = useMemo(() => groupPermissions(allPermissions), [allPermissions]);
  const selectedSet = useMemo(() => new Set(selected), [selected]);

  const toggle = (codename: string) => {
    if (disabled) return;
    onChange(selectedSet.has(codename) ? selected.filter((c) => c !== codename) : [...selected, codename]);
  };

  const toggleGroup = (codenames: string[]) => {
    if (disabled) return;
    const allSelected = codenames.every((c) => selectedSet.has(c));
    onChange(allSelected ? selected.filter((c) => !codenames.includes(c)) : [...new Set([...selected, ...codenames])]);
  };

  return (
    <div className="flex flex-col gap-base">
      {groups.map((group) => {
        const groupCodenames = group.permissions.map((p) => p.codename);
        const allSelected = groupCodenames.every((c) => selectedSet.has(c));
        const someSelected = groupCodenames.some((c) => selectedSet.has(c));

        return (
          <div key={group.key} className="flex flex-col gap-tight">
            <Checkbox
              checked={allSelected}
              indeterminate={!allSelected && someSelected}
              onChange={() => toggleGroup(groupCodenames)}
              disabled={disabled}
            >
              <span className="text-label-medium text-neutral-content">{group.title}</span>
            </Checkbox>
            <div className="flex flex-wrap gap-tighter pl-base">
              {group.permissions.map(({ codename, label }) => (
                <label
                  key={codename}
                  className={`flex items-center gap-tighter rounded-default p-tight ${
                    disabled ? "text-neutral-content-subtlest" : "text-neutral-content"
                  } bg-neutral-background`}
                >
                  <Checkbox checked={selectedSet.has(codename)} onChange={() => toggle(codename)} disabled={disabled}>
                    {label}
                  </Checkbox>
                </label>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
};
