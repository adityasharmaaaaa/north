import createClient from "openapi-fetch";

import type { components, paths } from "./schema";

export type S = components["schemas"];

export interface FieldError {
  loc: (string | number)[];
  msg: string;
}

/** A problem+json error from the API, with its stable machine-readable `code`. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly errors: FieldError[];

  constructor(status: number, body: unknown) {
    const b = (body ?? {}) as { detail?: unknown; code?: unknown; errors?: unknown };
    const errors = Array.isArray(b.errors) ? (b.errors as FieldError[]) : [];
    const detail =
      typeof b.detail === "string"
        ? b.detail
        : errors.length
          ? errors.map((e) => `${e.loc.slice(1).join(".")}: ${e.msg}`).join("; ")
          : `Request failed (${status})`;
    super(errors.length && b.code === "validation_error" ? `${detail}` : detail);
    this.status = status;
    this.code = typeof b.code === "string" ? b.code : "http_error";
    this.errors = errors;
  }
}

export const api = createClient<paths>({
  baseUrl: "",
  credentials: "same-origin",
  // Required by the API's CSRF check on every mutating request.
  headers: { "X-Requested-With": "fetch" },
});

type Result<T> = { data?: T; error?: unknown; response: Response };

/** Resolve an openapi-fetch call to its data, throwing ApiError on any non-2xx. */
export async function unwrap<T>(call: Promise<Result<T>>): Promise<T> {
  const { data, error, response } = await call;
  if (!response.ok) throw new ApiError(response.status, error);
  return data as T;
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error) return err.message;
  return "Something went wrong.";
}
