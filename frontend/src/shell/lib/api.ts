import type { FieldOpsEvent } from "../../types/events";
import { newTraceparent } from "./trace";

export type FieldOpsRole = "technician" | "planner";
export type DeskRole = "analyst" | "operations_manager" | "finance_lead" | "platform_admin";
export type Role = FieldOpsRole | DeskRole;

export interface RunOptions {
  rerank: boolean;
  guardrails: boolean;
  model: string;
}

const TOKEN_KEY = "fieldops-token";
export const getToken = (): string | null => sessionStorage.getItem(TOKEN_KEY);
export const setToken = (t: string | null): void => (t ? sessionStorage.setItem(TOKEN_KEY, t) : sessionStorage.removeItem(TOKEN_KEY));

/** A 401 means the session ended: drop the token so the access-code screen shows again. */
function checkAuth(r: Response): void {
  if (r.status === 401 && getToken()) {
    setToken(null);
    window.dispatchEvent(new Event("fieldops-auth"));
  }
}

function headers(role: Role, extra: Record<string, string> = {}): Record<string, string> {
  const token = getToken();
  return {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    "Content-Type": "application/json",
    "X-FieldOps-Role": role,
    "X-FieldOps-Session": sessionId(),
    traceparent: newTraceparent(),
    ...extra,
  };
}

let session: string | null = null;
function sessionId(): string {
  session ??= `ui-${Math.random().toString(36).slice(2, 10)}`;
  return session;
}

export async function getJson<T>(path: string, role: Role = "technician"): Promise<T> {
  const r = await fetch(path, { headers: headers(role) });
  checkAuth(r);
  if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 200)}`);
  return (await r.json()) as T;
}

export async function postJson<T>(path: string, body: unknown, role: Role): Promise<T> {
  const r = await fetch(path, { method: "POST", headers: headers(role), body: JSON.stringify(body) });
  checkAuth(r);
  if (!r.ok) {
    const detail = await r.text();
    let message = detail;
    try {
      message = (JSON.parse(detail) as { detail?: string }).detail ?? detail;
    } catch {
      /* plain text */
    }
    throw new Error(`${r.status}: ${message}`);
  }
  return (await r.json()) as T;
}

/** POST that answers with Server-Sent Events; calls onEvent for each FieldOps event until the stream ends. */
export async function streamRun(
  path: string,
  body: unknown,
  role: Role,
  onEvent: (ev: FieldOpsEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const r = await fetch(path, { method: "POST", headers: headers(role), body: JSON.stringify(body), signal });
  checkAuth(r);
  if (!r.ok || !r.body) throw new Error(`${r.status} ${(await r.text()).slice(0, 200)}`);
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut: number;
    while ((cut = buffer.search(/\r?\n\r?\n/)) >= 0) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut).replace(/^\r?\n\r?\n/, "");
      const data = block
        .split(/\r?\n/)
        .filter((l) => l.startsWith("data:"))
        .map((l) => l.slice(5).trimStart())
        .join("\n");
      if (data) onEvent(JSON.parse(data) as FieldOpsEvent);
    }
  }
}
