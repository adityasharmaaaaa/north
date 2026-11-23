import type { Metadata } from "next";
import { Suspense } from "react";

import { SettingsView } from "@/features/settings/settings-view";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsPage() {
  // The integrations section reads the OAuth callback's query string.
  return (
    <Suspense>
      <SettingsView />
    </Suspense>
  );
}
