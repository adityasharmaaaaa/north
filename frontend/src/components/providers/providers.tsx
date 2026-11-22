"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { useState, type ReactNode } from "react";
import { Toaster, toast } from "sonner";

import { ApiError, errorMessage } from "@/lib/api/client";

function onUnauthorized(err: unknown) {
  if (err instanceof ApiError && err.status === 401 && !window.location.pathname.startsWith("/login")) {
    // Full navigation on purpose: it drops every cached query of the expired session.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`;
    return true;
  }
  return false;
}

export function makeQueryClient() {
  return new QueryClient({
    queryCache: new QueryCache({ onError: (err) => void onUnauthorized(err) }),
    mutationCache: new MutationCache({
      onError: (err, _vars, _ctx, mutation) => {
        if (onUnauthorized(err) || mutation.meta?.silent) return;
        toast.error(errorMessage(err));
      },
    }),
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: true,
        retry: (count, err) => !(err instanceof ApiError && err.status < 500) && count < 2,
      },
    },
  });
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(makeQueryClient);
  return (
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
      <QueryClientProvider client={client}>
        {children}
        <Toaster position="bottom-right" richColors closeButton />
      </QueryClientProvider>
    </ThemeProvider>
  );
}
