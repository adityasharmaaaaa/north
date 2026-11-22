import "server-only";

import { cookies } from "next/headers";

import type { S } from "@/lib/api/client";

const API = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";
const COOKIE = process.env.SESSION_COOKIE_NAME ?? "cc_session";

/** Resolve the signed-in user on the server by forwarding the session cookie to the API.
 * Returns null when there is no valid session. Throws if the API is unreachable. */
export async function currentUser(): Promise<S["UserOut"] | null> {
  const token = (await cookies()).get(COOKIE)?.value;
  if (!token) return null;
  const res = await fetch(`${API}/api/v1/auth/me`, {
    headers: { cookie: `${COOKIE}=${token}` },
    cache: "no-store",
  });
  if (res.status === 401) return null;
  if (!res.ok) throw new Error(`API unavailable (${res.status})`);
  return (await res.json()) as S["UserOut"];
}
