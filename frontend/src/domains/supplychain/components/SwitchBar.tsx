import { useEffect, useState } from "react";
import { Link } from "react-router";
import type { HelpId } from "../../../help/help-content";
import { HelpTip } from "../../../shell/components/HelpTip";
import { Chip, Toggle } from "../../../shell/components/ui";
import { getJson, type DeskRole } from "../../../shell/lib/api";
import { useRun } from "../../../shell/lib/run-context";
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

function Select({ help, label, value, options, onChange, testId }: {
  help: HelpId;
  label: string;
  value: string;
  options: [value: string, label: string][];
  onChange: (v: string) => void;
  testId: string;
}) {
  return (
    <HelpTip id={help}>
      <label className="flex items-center gap-2 text-sm font-medium">
        {label}
        <select className="max-w-48 rounded border border-slate-300 bg-white px-2 py-1" value={value} onChange={(e) => onChange(e.target.value)} data-testid={testId}>
          {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
        </select>
      </label>
    </HelpTip>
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
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-slate-200 bg-white px-4 py-2" data-testid="switch-bar">
      {switches.recordedOnly ? (
        <HelpTip id="desk.recorded-only"><span data-testid="recorded-only"><Chip tone="amber">Recorded runs only</Chip></span></HelpTip>
      ) : (
        <>
          <HelpTip id="desk.switch.guardrails">
            <Toggle label="Guardrails" checked={switches.guardrails} onChange={(v) => setSwitch("guardrails", v)} testId="switch-guardrails" />
          </HelpTip>
          {switches.guardrails && railsOff.length > 0 && (
            <Link to={`${BASE}/guardrails`} className="-ml-3 rounded-full bg-ember/15 px-2 py-0.5 text-xs font-semibold text-ember-dark">{railsOff.length} off</Link>
          )}
          <HelpTip id="desk.switch.router">
            <Toggle label="Router" checked={switches.router} onChange={(v) => setSwitch("router", v)} testId="switch-router" />
          </HelpTip>
          <Select help="desk.switch.model" label="Model" value={switches.model} onChange={(v) => setSwitch("model", v)} testId="switch-model"
            options={(offered?.models ?? [switches.model]).map((id) => [id, modelName(id)])} />
          <Select help="desk.switch.data-plane" label="Data" value={switches.dataPlane} onChange={(v) => setSwitch("dataPlane", v)} testId="switch-data-plane"
            options={named(offered?.data_planes, switches.dataPlane)} />
          <Select help="desk.switch.endpoint" label="Endpoint" value={switches.endpoint} onChange={(v) => setSwitch("endpoint", v)} testId="switch-endpoint"
            options={named(offered?.endpoints, switches.endpoint)} />
          <Select help="desk.switch.role" label="Role" value={switches.deskRole} onChange={(v) => setSwitch("deskRole", v as DeskRole)} testId="switch-role"
            options={Object.entries(ROLE)} />
          <HelpTip id="switch.replay">
            <Toggle label="Replay" checked={switches.replay} onChange={(v) => setSwitch("replay", v)} testId="switch-replay" />
          </HelpTip>
        </>
      )}
      <span className="ml-auto">
        <HelpTip id="switch.present">
          <Toggle label="Large type" checked={switches.present} onChange={(v) => setSwitch("present", v)} />
        </HelpTip>
      </span>
    </div>
  );
}
