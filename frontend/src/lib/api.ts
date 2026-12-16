/**
 * Typed fetch wrapper for the FINORA API.
 *
 * Requests go to same-origin `/api/v1/*`, which Next.js rewrites to FastAPI, so
 * the HttpOnly session cookie is first-party. State-changing requests echo the
 * CSRF cookie in `X-CSRF-Token` (double-submit pattern).
 */

export const API_BASE = "/api/v1";
const CSRF_COOKIE = "finora_csrf";
const CSRF_HEADER = "X-CSRF-Token";

export type ApiErrorBody = {
  code: string;
  message: string;
  details?: unknown;
};

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: unknown;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.name = "ApiError";
    this.status = status;
    this.code = body.code;
    this.details = body.details;
  }

  /** The message plus which fields failed, e.g. "Some fields are invalid. Timezone: Unknown time zone". */
  get summary(): string {
    const fields = Object.entries(this.fieldErrors);
    if (!fields.length) return this.message;
    const label = (f: string) => { const t = f.replace(/_/g, " ").replace(/\./g, " › "); return t.charAt(0).toUpperCase() + t.slice(1); };
    return `${this.message} ${fields.map(([f, m]) => `${label(f)}: ${m.replace(/^Value error, /, "")}`).join("; ")}`;
  }

  /** Field-level validation messages, keyed by field name. */
  get fieldErrors(): Record<string, string> {
    if (!Array.isArray(this.details)) return {};
    return Object.fromEntries(
      (this.details as { field: string; message: string }[]).map((d) => [d.field, d.message]),
    );
  }
}

function readCookie(name: string): string | undefined {
  if (typeof document === "undefined") return undefined;
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith(`${name}=`))
    ?.slice(name.length + 1);
}

type RequestOptions = Omit<RequestInit, "body"> & { json?: unknown };

export async function api<T>(path: string, { json, headers, method = "GET", ...init }: RequestOptions = {}): Promise<T> {
  const h = new Headers(headers);
  h.set("Accept", "application/json");
  if (json !== undefined) h.set("Content-Type", "application/json");
  if (!["GET", "HEAD", "OPTIONS"].includes(method.toUpperCase())) {
    const csrf = readCookie(CSRF_COOKIE);
    if (csrf) h.set(CSRF_HEADER, decodeURIComponent(csrf));
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      method,
      headers: h,
      credentials: "same-origin",
      body: json === undefined ? undefined : JSON.stringify(json),
    });
  } catch {
    throw new ApiError(0, {
      code: "network_error",
      message: "Can't reach FINORA right now. Check your connection and try again.",
    });
  }

  if (res.status === 204) return undefined as T;
  const text = await res.text();
  const data = text ? safeJson(text) : undefined;

  if (!res.ok) {
    const body = (data as { error?: ApiErrorBody } | undefined)?.error ?? {
      code: `http_${res.status}`,
      message: res.status >= 500 ? "The server ran into a problem. Please try again." : res.statusText,
    };
    throw new ApiError(res.status, body);
  }
  return data as T;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}
