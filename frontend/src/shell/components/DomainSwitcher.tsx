import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { available, type Domain } from "../domain";
import { getJson } from "../lib/api";
import { useRun } from "../lib/run-context";
import { HelpTip } from "./HelpTip";
import { Select } from "./ui";

export function DomainSwitcher({ domains, current }: { domains: readonly Domain[]; current: Domain }) {
  const [loaded, setLoaded] = useState<string[] | null>(null);
  const navigate = useNavigate();
  const { stop } = useRun();
  useEffect(() => {
    getJson<{ id: string }[]>("/api/domains").then((d) => setLoaded(d.map((x) => x.id)), () => setLoaded(null));
  }, []);
  return (
    <HelpTip id="switch.domain" full>
      <Select
        aria-label="Product"
        wrapClassName="w-full"
        className="h-10 font-semibold"
        value={current.id}
        onChange={(e) => {
          stop();
          void navigate(domains.find((d) => d.id === e.target.value)?.home || "/");
        }}
        data-testid="switch-domain"
      >
        {available(domains, loaded, current).map((d) => (
          <option key={d.id} value={d.id}>
            {d.title.accent} {d.title.rest}
          </option>
        ))}
      </Select>
    </HelpTip>
  );
}
