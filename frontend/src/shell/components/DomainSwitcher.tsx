import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { available, type Domain } from "../domain";
import { getJson } from "../lib/api";
import { useRun } from "../lib/run-context";
import { HelpTip } from "./HelpTip";

export function DomainSwitcher({ domains, current }: { domains: readonly Domain[]; current: Domain }) {
  const [loaded, setLoaded] = useState<string[] | null>(null);
  const navigate = useNavigate();
  const { stop } = useRun();
  useEffect(() => {
    getJson<{ id: string }[]>("/api/domains").then((d) => setLoaded(d.map((x) => x.id)), () => setLoaded(null));
  }, []);
  return (
    <HelpTip id="switch.domain">
      <select
        aria-label="Domain"
        className="rounded border border-white/20 bg-ink px-2 py-1 text-sm text-white"
        value={current.id}
        onChange={(e) => {
          stop();
          void navigate(domains.find((d) => d.id === e.target.value)?.base || "/");
        }}
        data-testid="switch-domain"
      >
        {available(domains, loaded, current).map((d) => (
          <option key={d.id} value={d.id}>
            {d.title.accent} {d.title.rest}
          </option>
        ))}
      </select>
    </HelpTip>
  );
}
