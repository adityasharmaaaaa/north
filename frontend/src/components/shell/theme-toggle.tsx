"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { useSyncExternalStore } from "react";

import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { useUpdateSettings } from "@/features/me/api";

const subscribe = () => () => {};

export function ThemeToggle() {
  const { theme, setTheme, resolvedTheme } = useTheme();
  // Avoid a hydration mismatch: the theme is only known on the client.
  const mounted = useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );
  const save = useUpdateSettings();
  const choose = (t: "light" | "dark" | "system") => {
    setTheme(t);
    save.mutate({ theme: t });
  };
  const Icon = !mounted ? Monitor : resolvedTheme === "dark" ? Moon : Sun;
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={`Theme: ${mounted ? theme : "system"}`}>
          <Icon className="size-4" aria-hidden />
        </Button>
      </MenuTrigger>
      <MenuContent>
        <MenuItem icon={<Sun className="size-4" />} onSelect={() => choose("light")}>
          Light
        </MenuItem>
        <MenuItem icon={<Moon className="size-4" />} onSelect={() => choose("dark")}>
          Dark
        </MenuItem>
        <MenuItem icon={<Monitor className="size-4" />} onSelect={() => choose("system")}>
          System
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}
