import { Link } from "react-router";
import { HelpTip } from "../../../shell/components/HelpTip";
import { RunSettings, Setting } from "../../../shell/components/RunSettings";
import { Select, Toggle } from "../../../shell/components/ui";
import { MODELS, useRun } from "../../../shell/lib/run-context";

export function SwitchBar() {
  const { switches, setSwitch } = useRun();
  const model = MODELS.find((m) => m.id === switches.model)?.label ?? switches.model;
  const off = switches.guardrails ? switches.railsOff.length : 0;
  return (
    <>
      {off > 0 && (
        <Link to="/guardrails" className="rounded-full bg-ember/15 px-2 py-0.5 text-xs font-semibold text-ember-dark" data-testid="rails-off-chip">
          {off} {off === 1 ? "rail" : "rails"} off
        </Link>
      )}
      <HelpTip id="switch.replay">
        <Toggle label="Replay" checked={switches.replay} onChange={(v) => setSwitch("replay", v)} testId="switch-replay" />
      </HelpTip>
      <HelpTip id="switch.role">
        <Select aria-label="Role" value={switches.role} onChange={(e) => setSwitch("role", e.target.value as "technician" | "planner")} data-testid="switch-role">
          <option value="technician">Technician</option>
          <option value="planner">Planner</option>
        </Select>
      </HelpTip>
      <RunSettings
        summary={`${model.replace("Nemotron 3.5 ", "")} · guardrails ${switches.guardrails ? "on" : "off"}`}
        changed={!switches.guardrails || off > 0 || !switches.rerank || switches.model !== MODELS[0].id}
      >
        <Setting help="switch.model" label="Model">
          <Select aria-label="Model" value={switches.model} onChange={(e) => setSwitch("model", e.target.value)} data-testid="switch-model">
            {MODELS.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
          </Select>
        </Setting>
        <Setting help="switch.guardrails" label="Guardrails" note={<Link className="link" to="/guardrails">Choose single rails</Link>}>
          <Toggle hideLabel label="Guardrails" checked={switches.guardrails} onChange={(v) => setSwitch("guardrails", v)} testId="switch-guardrails" />
        </Setting>
        <Setting help="switch.rerank" label="Rerank" note="No effect while search runs on keywords">
          <Toggle hideLabel label="Rerank" checked={switches.rerank} onChange={(v) => setSwitch("rerank", v)} testId="switch-rerank" />
        </Setting>
      </RunSettings>
    </>
  );
}
