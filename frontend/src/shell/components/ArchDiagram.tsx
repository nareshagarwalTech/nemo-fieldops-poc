import { Background, Controls, Handle, MarkerType, Position, ReactFlow, ReactFlowProvider, useReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { Fragment, useEffect, useMemo, useRef } from "react";
import { ACTOR } from "../lib/actors";
import { edgesOn, type ArchModel, type ArchNode, type Health } from "../lib/arch";
import { cn } from "../lib/utils";

const COL = 192, ROW = 104, W = 172, H = 60, TOP = 26, COLS = 6;

type BoxData = { node: ArchNode; order: number | null; dim: boolean; idle: boolean; optional: boolean; stopped: boolean };
type LaneData = { title: string };

function Box({ data }: NodeProps<Node<BoxData>>) {
  const { node, order, dim, idle, optional, stopped } = data;
  const a = ACTOR[node.actor];
  return (
    <div
      data-testid={`arch-node-${node.id}`}
      data-on={order !== null}
      className={cn(
        "flex size-full items-center gap-2 rounded-lg border bg-card px-2.5 text-left shadow-sm transition-[opacity,box-shadow]",
        order !== null && "border-2 shadow-md", order !== null && a.border,
        (idle || optional) && "border-dashed",
        idle && "bg-muted",
        dim && "opacity-60",
        stopped && "border-destructive bg-destructive-soft ring-4 ring-destructive/30",
      )}
    >
      {(["Top", "Bottom", "Left", "Right"] as const).map((side) => (
        <Fragment key={side}>
          <Handle id={`s${side}`} type="source" position={Position[side]} isConnectable={false} className="!size-1 !min-h-0 !min-w-0 !border-0 !bg-transparent" />
          <Handle id={`t${side}`} type="target" position={Position[side]} isConnectable={false} className="!size-1 !min-h-0 !min-w-0 !border-0 !bg-transparent" />
        </Fragment>
      ))}
      <span className={cn("grid size-7 shrink-0 place-items-center rounded-md", idle ? "bg-secondary-hover text-muted-foreground" : cn(a.soft, a.text))}><a.icon className="size-4" aria-hidden /></span>
      <span className="min-w-0">
        <span className="line-clamp-2 text-[12.5px] font-semibold leading-tight">{node.label}</span>
        <span className="block truncate text-xs leading-tight text-muted-foreground">{stopped ? "stopped here" : idle ? "not in use now" : node.sub}</span>
      </span>
      {order !== null && <span className={cn("absolute -left-2 -top-2 grid size-5 place-items-center rounded-full text-xs font-semibold text-background", stopped ? "bg-destructive" : a.bg)}>{order}</span>}
    </div>
  );
}

function Lane({ data }: NodeProps<Node<LaneData>>) {
  return <div className="size-full rounded-xl bg-muted/80 px-3 py-1 text-[11.5px] font-medium text-muted-foreground">{data.title}</div>;
}

/** Where the lines meet a box. Said up front: measured handles are lost for a moment each time a step rebuilds the boxes, and the lines with them. */
const handlesFor = (w: number) => ([["Top", w / 2, 0], ["Bottom", w / 2, H], ["Left", 0, H / 2], ["Right", w, H / 2]] as const).flatMap(([side, x, y]) =>
  (["source", "target"] as const).map((type) => ({ id: `${type[0]}${side}`, type, position: Position[side], x, y, width: 0, height: 0 })));

const nodeTypes = { box: Box, lane: Lane };

interface Props {
  model: ArchModel;
  path: readonly string[];
  health: Health | null;
  onNode: (id: string) => void;
  /** The part that refused to let the request go further. */
  stopped?: string;
}

function Flow({ model, path, health, onNode, stopped }: Props) {
  const { fitView } = useReactFlow();
  const frame = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!frame.current) return;
    const seen = new ResizeObserver(() => void fitView({ padding: 0.02 }));
    seen.observe(frame.current);
    return () => seen.disconnect();
  }, [fitView]);
  const nodes = useMemo<Node[]>(() => [
    ...model.lanes.map((l): Node<LaneData> => ({
      id: `lane-${l.row}`, type: "lane", position: { x: 0, y: l.row * ROW }, data: { title: l.title }, width: COLS * COL + 12, height: ROW - 10, zIndex: -1, selectable: false, focusable: false,
    })),
    ...model.nodes.map((n): Node<BoxData> => {
      const at = path.indexOf(n.id);
      const status = n.status?.(health).status ?? "used";
      const width = W + ((n.span ?? 1) - 1) * COL;
      return {
        id: n.id, type: "box", ariaLabel: `${n.label}, ${n.sub}`,
        position: { x: 14 + n.col * COL, y: TOP + n.row * ROW }, width, height: H, measured: { width, height: H }, handles: handlesFor(width),
        data: { node: n, order: at >= 0 ? at + 1 : null, dim: path.length > 0 && at < 0, idle: status === "standby", optional: status === "optional", stopped: n.id === stopped },
      };
    }),
  ], [model, path, health, stopped]);
  const edges = useMemo<Edge[]>(() => {
    const at = new Map(model.nodes.map((n) => [n.id, n]));
    const on = edgesOn(model, path);
    return model.edges.map(([from, to, label]) => {
      const a = at.get(from)!, b = at.get(to)!;
      const [s, t] = a.row === b.row ? (a.col < b.col ? ["Right", "Left"] : ["Left", "Right"]) : a.row < b.row ? ["Bottom", "Top"] : ["Top", "Bottom"];
      const id = `${from}-${to}`;
      // A line over several rows turns in the gap next to where it starts, so it does not cross the boxes between.
      const stepPosition = a.row === b.row ? 0.5 : (ROW - H) / 2 / (Math.abs(a.row - b.row) * ROW - H);
      const lit = on.has(id);
      // The colour of a lit line is the one of the part the request goes to.
      const color = lit ? ACTOR[(path.indexOf(from) < path.indexOf(to) ? b : a).actor].color : "var(--muted-foreground)";
      return {
        id, source: from, target: to, sourceHandle: `s${s}`, targetHandle: `t${t}`, type: "smoothstep", pathOptions: { stepPosition }, animated: lit, focusable: false, zIndex: lit ? 1 : 0,
        label: lit ? label : undefined, labelStyle: { fontSize: 11, fontWeight: 600 }, labelBgPadding: [5, 2] as [number, number], labelBgBorderRadius: 4,
        style: { stroke: color, strokeWidth: lit ? 2.5 : 1.25, opacity: path.length && !lit ? 0.5 : 1 }, markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 },
      };
    });
  }, [model, path]);
  return (
    <div className="overflow-x-auto"><div ref={frame} className="aspect-[1164/724] max-h-[max(26rem,calc(100svh-13rem))] w-full min-w-[40rem]" data-testid="arch-diagram">
      <ReactFlow
        nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.02 }} minZoom={0.3} maxZoom={1.6}
        nodesDraggable={false} nodesConnectable={false} elementsSelectable zoomOnScroll={false} preventScrolling={false}
        onNodeClick={(_, n) => n.type === "box" && onNode(n.id)}
        aria-label="Architecture diagram"
      >
        <Background gap={24} color="var(--border)" />
        <Controls showInteractive={false} position="top-right" orientation="horizontal" />
      </ReactFlow>
    </div></div>
  );
}

/** Every component as a box, every connection as a line, and the parts one step touches lit up in order. */
export function ArchDiagram(props: Props) {
  return <ReactFlowProvider><Flow {...props} /></ReactFlowProvider>;
}
