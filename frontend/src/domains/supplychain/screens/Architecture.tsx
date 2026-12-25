import { ArrowRight } from "lucide-react";
import { Fragment } from "react";
import { HelpTip } from "../../../shell/components/HelpTip";
import { Card, Chip } from "../../../shell/components/ui";

const SCALING: [title: string, note: string][] = [
  ["Cases wait in the event log", "24 partitions share them out"],
  ["KEDA counts the waiting cases", "and sets 1 to 8 workers"],
  ["Each worker takes 8 cases", "at most 6 for one customer"],
  ["Every finished step is saved", "in Postgres"],
];
const LATER: [string, string][] = [
  ["Our own model server (NIM or vLLM)", "Scripts are ready for one GPU session. Until it runs, every model call goes to NVIDIA's hosted service."],
  ["Kubernetes in the cloud", "The same manifests run on one laptop today. A managed cluster would add node pools, private networking and backups."],
  ["A real ERP connection", "The mock ERP has the same contract: an action has an ID, is applied once and is confirmed by an event."],
  ["Single sign-on", "Roles are chosen in the menu. A real deployment takes them from the company's sign-in."],
  ["A sandbox around the agents", "The agents have only named read-only tools, so nothing needs one yet. An agent that runs code would."],
];

export function Scaling() {
  return (
    <Card title="How it scales, and what happens when a worker dies" right={<Chip>local cluster</Chip>}>
      <ol className="flex flex-col gap-2 lg:flex-row lg:items-stretch">
        {SCALING.map(([k, v], i) => (
          <Fragment key={k}>
            {i > 0 && <li aria-hidden className="hidden items-center text-muted-foreground lg:flex"><ArrowRight className="size-4" /></li>}
            <li className="flex-1 rounded-lg border bg-muted/60 p-3 text-sm"><p className="font-semibold">{k}</p><p className="text-muted-foreground">{v}</p></li>
          </Fragment>
        ))}
      </ol>
      <p className="mt-3 text-sm">A worker can stop at any moment. Another one takes its cases and continues from the last saved step. Load tests use recorded model answers, so they measure this system and not NVIDIA's service.</p>
    </Card>
  );
}

export function Later() {
  return (
    <Card title="Designed, not built" right={<HelpTip id="architecture.later"><Chip tone="amber">not built</Chip></HelpTip>}>
      <dl className="grid gap-4 text-sm md:grid-cols-2 xl:grid-cols-3" data-testid="not-built">
        {LATER.map(([k, v]) => <div key={k}><dt className="font-semibold">{k}</dt><dd className="text-muted-foreground">{v}</dd></div>)}
      </dl>
    </Card>
  );
}
