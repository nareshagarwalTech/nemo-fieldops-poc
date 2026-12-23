import { useEffect, useState, type ReactNode } from "react";
import { getToken, setToken } from "../lib/api";
import { Button, Card } from "./ui";

/** Shows the access-code screen when the deployment requires one and this tab has no valid session. */
export function AccessGate({ children }: { children: ReactNode }) {
  const [required, setRequired] = useState<boolean | null>(null);
  const [token, setTok] = useState(getToken());
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    fetch("/api/session/status")
      .then((r) => r.json() as Promise<{ required: boolean }>)
      .then((d) => setRequired(d.required), () => setRequired(false));
    const onAuth = () => setTok(getToken());
    window.addEventListener("fieldops-auth", onAuth);
    return () => window.removeEventListener("fieldops-auth", onAuth);
  }, []);

  if (required === null) return null;
  if (!required || token) return <>{children}</>;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const r = await fetch("/api/session", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }) });
    const body = (await r.json()) as { token?: string; detail?: string };
    if (r.ok && body.token) {
      setToken(body.token);
      setTok(body.token);
    } else setError(body.detail ?? `error ${r.status}`);
  }

  return (
    <div className="grid h-screen place-items-center bg-slate-100 p-4">
      <Card title="FieldOps Copilot demo" className="w-full max-w-md">
        <p className="mb-3 text-sm text-slate-600">A hands-on proof of concept on NVIDIA's NeMo agent stack. All data is synthetic. Enter the access code you were given.</p>
        <form onSubmit={submit} className="flex gap-2">
          <input type="password" autoComplete="off" value={code} onChange={(e) => setCode(e.target.value)} className="flex-1 rounded border border-slate-300 px-3 py-2" aria-label="Access code" data-testid="access-code" />
          <Button type="submit" disabled={!code}>Enter</Button>
        </form>
        {error && <p className="mt-2 text-sm text-red-700" data-testid="access-error">{error}</p>}
      </Card>
    </div>
  );
}
