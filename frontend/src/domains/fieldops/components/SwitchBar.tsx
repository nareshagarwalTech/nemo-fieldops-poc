import { Link } from "react-router";
import { HelpTip } from "../../../shell/components/HelpTip";
import { Toggle } from "../../../shell/components/ui";
import { MODELS, useRun } from "../../../shell/lib/run-context";

export function SwitchBar() {
  const { switches, setSwitch } = useRun();
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-slate-200 bg-white px-4 py-2" data-testid="switch-bar">
      <HelpTip id="switch.rerank">
        <Toggle label="Rerank" checked={switches.rerank} onChange={(v) => setSwitch("rerank", v)} testId="switch-rerank" />
      </HelpTip>
      <HelpTip id="switch.guardrails">
        <Toggle
          label="Guardrails"
          checked={switches.guardrails}
          onChange={(v) => setSwitch("guardrails", v)}
          testId="switch-guardrails"
        />
      </HelpTip>
      {switches.guardrails && switches.railsOff.length > 0 && (
        <Link to="/guardrails" className="-ml-4 rounded-full bg-ember/15 px-2 py-0.5 text-xs font-semibold text-ember-dark" data-testid="rails-off-chip">
          {switches.railsOff.length} {switches.railsOff.length === 1 ? "rail" : "rails"} off
        </Link>
      )}
      <HelpTip id="switch.model">
        <label className="flex items-center gap-2 text-sm font-medium">
          Model
          <select
            className="rounded border border-slate-300 bg-white px-2 py-1"
            value={switches.model}
            onChange={(e) => setSwitch("model", e.target.value)}
            data-testid="switch-model"
          >
            {MODELS.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
      </HelpTip>
      <HelpTip id="switch.role">
        <label className="flex items-center gap-2 text-sm font-medium">
          Role
          <select
            className="rounded border border-slate-300 bg-white px-2 py-1"
            value={switches.role}
            onChange={(e) => setSwitch("role", e.target.value as "technician" | "planner")}
            data-testid="switch-role"
          >
            <option value="technician">Technician</option>
            <option value="planner">Planner</option>
          </select>
        </label>
      </HelpTip>
      <HelpTip id="switch.replay">
        <Toggle label="Replay" checked={switches.replay} onChange={(v) => setSwitch("replay", v)} testId="switch-replay" />
      </HelpTip>
      <span className="ml-auto">
        <HelpTip id="switch.present">
          <Toggle label="Large type" checked={switches.present} onChange={(v) => setSwitch("present", v)} />
        </HelpTip>
      </span>
    </div>
  );
}
