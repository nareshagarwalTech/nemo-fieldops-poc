import { useEffect, useState } from "react";
import { Link } from "react-router";
import { HelpTip } from "../../../shell/components/HelpTip";
import { RunSettings, Setting } from "../../../shell/components/RunSettings";
import { Chip, Select, Toggle } from "../../../shell/components/ui";
import { getJson, type DeskRole } from "../../../shell/lib/api";
import { MODELS, useRun } from "../../../shell/lib/run-context";
import { API, BASE, ROLE, useDesk } from "../lib";

interface Settings {
  models: string[];
  data_planes: string[];
  default_data_plane: string;
  endpoints: string[];
  recorded_only: boolean;
}
const NAME: Record<string, string> = { local: "Local tables", databricks: "Databricks", hosted: "NVIDIA hosted" };
const modelName = (id: string) => id.replace(/^.*\//, "").replace(/-\d+b.*$/, "").replaceAll("-", " ");

function Pick({ label, value, options, onChange, testId }: { label: string; value: string; options: [value: string, label: string][]; onChange: (v: string) => void; testId: string }) {
  return (
    <Select aria-label={label} wrapClassName="max-w-44" value={value} onChange={(e) => onChange(e.target.value)} data-testid={testId}>
      {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
    </Select>
  );
}

export function SwitchBar() {
  const { switches, setSwitch } = useRun();
  const { railsOff } = useDesk();
  const [offered, setOffered] = useState<Settings | null>(null);
  useEffect(() => {
    getJson<Settings>(`${API}/settings`).then(
      (s) => {
        setOffered(s);
        setSwitch("dataPlane", s.default_data_plane);
        setSwitch("recordedOnly", s.recorded_only);
      },
      () => setOffered(null),
    );
  }, [setSwitch]);
  const named = (ids: string[] | undefined, now: string): [string, string][] => (ids ?? [now]).map((id) => [id, NAME[id] ?? id]);
  if (switches.recordedOnly)
    return <HelpTip id="desk.recorded-only"><span data-testid="recorded-only"><Chip tone="amber">Recorded runs only</Chip></span></HelpTip>;
  const off = switches.guardrails ? railsOff.length : 0;
  return (
    <>
      {off > 0 && <Link to={`${BASE}/guardrails`} className="rounded-full bg-ember/15 px-2 py-0.5 text-xs font-semibold text-ember-dark">{off} {off === 1 ? "rail" : "rails"} off</Link>}
      <HelpTip id="switch.replay">
        <Toggle label="Replay" checked={switches.replay} onChange={(v) => setSwitch("replay", v)} testId="switch-replay" />
      </HelpTip>
      <HelpTip id="desk.switch.role">
        <Pick label="Role" value={switches.deskRole} onChange={(v) => setSwitch("deskRole", v as DeskRole)} testId="switch-role" options={Object.entries(ROLE)} />
      </HelpTip>
      <RunSettings
        summary={`${modelName(switches.model).replace(/^nemotron [\d.]+ /, "").replace(/ vl$/, "").replace(/^./, (c) => c.toUpperCase())} · guardrails ${switches.guardrails ? "on" : "off"}`}
        changed={!switches.guardrails || off > 0 || !switches.router || switches.model !== MODELS[0].id}
      >
        <Setting help="desk.switch.model" label="Model">
          <Pick label="Model" value={switches.model} onChange={(v) => setSwitch("model", v)} testId="switch-model" options={(offered?.models ?? [switches.model]).map((id) => [id, modelName(id)])} />
        </Setting>
        <Setting help="desk.switch.router" label="Router" note="Triage on the small model">
          <Toggle hideLabel label="Router" checked={switches.router} onChange={(v) => setSwitch("router", v)} testId="switch-router" />
        </Setting>
        <Setting help="desk.switch.guardrails" label="Guardrails" note={<Link className="link" to={`${BASE}/guardrails`}>Choose single rails</Link>}>
          <Toggle hideLabel label="Guardrails" checked={switches.guardrails} onChange={(v) => setSwitch("guardrails", v)} testId="switch-guardrails" />
        </Setting>
        <Setting help="desk.switch.data-plane" label="Data">
          <Pick label="Data" value={switches.dataPlane} onChange={(v) => setSwitch("dataPlane", v)} testId="switch-data-plane" options={named(offered?.data_planes, switches.dataPlane)} />
        </Setting>
        <Setting help="desk.switch.endpoint" label="Endpoint">
          <Pick label="Endpoint" value={switches.endpoint} onChange={(v) => setSwitch("endpoint", v)} testId="switch-endpoint" options={named(offered?.endpoints, switches.endpoint)} />
        </Setting>
      </RunSettings>
    </>
  );
}
