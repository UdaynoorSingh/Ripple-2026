import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Background,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Node,
  type NodeProps,
  type Edge,
  type FitViewOptions,
} from '@xyflow/react';
import { ArrowUpRight, Plus, Minus, Scan, Info, Network, Rows3, PencilLine, Zap } from 'lucide-react';
import { Tile, Badge, Modal } from './Shared';
import { labels } from '../lib/api';
import type { Arrangement, EventPlan } from '../lib/types';

const layout: Record<string, [number, number]> = {
  venue: [400, 205],
  seating: [151, 122],
  decor: [649, 122],
  catering: [151, 288],
  transport: [649, 288],
  guests: [86, 39],
  access: [294, 39],
  lighting: [506, 39],
  photo: [714, 39],
  counters: [86, 371],
  power: [294, 371],
  parking: [506, 371],
  directions: [714, 371],
};
const compactLayout: Record<string, [number, number]> = {
  guests: [92, 40],
  seating: [305, 40],
  access: [518, 40],
  lighting: [92, 138],
  parking: [518, 138],
  decor: [92, 236],
  venue: [305, 236],
  transport: [518, 236],
  photo: [92, 334],
  directions: [518, 334],
  counters: [92, 432],
  catering: [305, 432],
  power: [518, 432],
};
const fit: FitViewOptions = { padding: 0.095, maxZoom: 1.18, minZoom: 0.22 };
const statusColors = { ok: '#9ebbb7', critical: '#dc6a63', warning: '#dda44a', resolved: '#70a3e5' };
type MapNode = Node<{ arr: Arrangement }, 'arrangement'>;

function Item({ data: { arr } }: NodeProps<MapNode>) {
  return (
    <div
      className={'map-chip ' + arr.status + (arr.id === 'venue' ? ' root-node' : '')}
      title={arr.label + ' · ' + labels[arr.status]}
    >
      {[Position.Top, Position.Bottom, Position.Left, Position.Right].map((pos) => (
        <span key={pos}>
          <Handle type="target" id={'in' + pos} position={pos} />
          <Handle type="source" id={'out' + pos} position={pos} />
        </span>
      ))}
      <Tile id={arr.id} />
      <b>{arr.label}</b>
      <i className="dot" />
    </div>
  );
}
const nodeTypes = { arrangement: Item };
function direction(from: number[], to: number[]) {
  const [dx, dy] = [to[0] - from[0], to[1] - from[1]];
  if (Math.abs(dy) < 50 || (Math.abs(dx) > 165 && Math.abs(dy) < 120))
    return dx > 0 ? ['right', 'left'] : ['left', 'right'];
  return dy > 0 ? ['bottom', 'top'] : ['top', 'bottom'];
}

function MapCanvas({ event, choose }: { event: EventPlan; choose: (a: Arrangement) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const flow = useReactFlow();
  const [compact, setCompact] = useState(false);
  const { nodes, edges } = useMemo(() => {
    const positions = { ...(compact ? compactLayout : layout) };
    let i = 0;
    for (const n of event.nodes)
      if (!Object.hasOwn(layout, n.id)) {
        positions[n.id] = compact
          ? [92 + (i % 3) * 213, 529 + Math.floor(i / 3) * 96]
          : [86 + (i % 4) * 209, 463 + Math.floor(i / 4) * 89];
        i++;
      }
    const nodes: MapNode[] = event.nodes.map((arr) => {
      const [x, y] = positions[arr.id];
      return {
        id: arr.id,
        type: 'arrangement',
        position: { x, y },
        data: { arr },
        ariaLabel: arr.label + ', ' + labels[arr.status],
      };
    });
    const edges: Edge[] = event.edges.map(([source, target], i) => {
      const [a, b] = direction(positions[source], positions[target]);
      const status = event.nodes.find((n) => n.id === target)!.status;
      return {
        source,
        target,
        id: 'e' + i,
        sourceHandle: 'out' + a,
        targetHandle: 'in' + b,
        type: 'default',
        animated: status === 'critical' || status === 'warning',
        style: { stroke: statusColors[status], strokeWidth: 1.8 },
      };
    });
    return { nodes, edges };
  }, [event, compact]);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      setCompact(entry.contentRect.width < 575);
      void flow.fitView(fit);
    });
    requestAnimationFrame(() => void flow.fitView(fit));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, [flow, nodes.length, compact]);
  return (
    <div
      className={compact ? 'map-canvas narrow' : 'map-canvas'}
      ref={box}
      onKeyDown={(e) => {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        const id = (e.target as HTMLElement).closest('.react-flow__node')?.getAttribute('data-id');
        const arr = event.nodes.find((n) => n.id === id);
        if (arr) {
          e.preventDefault();
          choose(arr);
        }
      }}
    >
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeOrigin={[0.5, 0.5]}
        nodeTypes={nodeTypes}
        nodesConnectable={false}
        nodesDraggable={false}
        elementsSelectable={false}
        nodesFocusable
        edgesFocusable={false}
        minZoom={0.18}
        maxZoom={2}
        zoomOnScroll={false}
        preventScrolling={false}
        onNodeClick={(_, node) => choose(node.data.arr)}
        fitView
        fitViewOptions={fit}
      >
        <Background gap={18} color="#ccdcd9" size={1.05} />
      </ReactFlow>
      <div className="zoom-group">
        <button aria-label="Zoom in" onClick={() => flow.zoomIn({ duration: 200 })}>
          <Plus />
        </button>
        <button aria-label="Zoom out" onClick={() => flow.zoomOut({ duration: 200 })}>
          <Minus />
        </button>
        <button aria-label="Fit graph" onClick={() => flow.fitView({ ...fit, duration: 280 })}>
          <Scan />
        </button>
      </div>
    </div>
  );
}
type GraphProps = {
  event: EventPlan;
  expand?: () => void;
  edit?: () => void;
  report?: (node: string) => void;
};
export default function Graph({ event, expand, edit, report }: GraphProps) {
  const [chosen, choose] = useState<Arrangement | null>(null);
  const [list, setList] = useState(false);
  const [help, showHelp] = useState(false);
  const neighbours = (id: string, down: boolean) =>
    event.edges
      .filter((pair) => pair[down ? 0 : 1] === id)
      .map((pair) => event.nodes.find((n) => n.id === pair[down ? 1 : 0])!);
  return (
    <section className={'card graph-card ' + (expand ? 'preview' : 'full')}>
      <div className="panel-title">
        <div className="flex items-center gap-2">
          <h2>Ripple graph</h2>
          <button className="info" onClick={() => showHelp(true)} aria-label="How the graph works">
            <Info size={15} />
          </button>
        </div>
        <div className="flex items-center gap-3">
          {expand ? (
            <button className="text-btn" onClick={expand}>
              View full graph <ArrowUpRight />
            </button>
          ) : (
            <button className="btn compact" onClick={() => setList(!list)}>
              {list ? <Network /> : <Rows3 />}
              {list ? 'Graph view' : 'List view'}
            </button>
          )}
        </div>
      </div>
      {list ? (
        <div className="row-list">
          {event.nodes.map((n) => (
            <button key={n.id} onClick={() => choose(n)}>
              <Tile id={n.id} />
              <div className="grow">
                <b>{n.label}</b>
                <div className="muted">{n.detail}</div>
              </div>
              <Badge status={n.status} />
            </button>
          ))}
        </div>
      ) : (
        <ReactFlowProvider>
          <MapCanvas event={event} choose={choose} />
        </ReactFlowProvider>
      )}
      <div className="legend">
        {(['ok', 'warning', 'critical', 'resolved'] as const).map((s) => (
          <span key={s} className={s}>
            <i className="dot" />
            {labels[s]}
          </span>
        ))}
      </div>
      {chosen && (
        <Modal title="Arrangement details" close={() => choose(null)}>
          <div className="flex items-center gap-3">
            <Tile id={chosen.id} />
            <h3 className="grow">{chosen.label}</h3>
            <Badge status={chosen.status} />
          </div>
          <p className="callout">{chosen.detail || 'No instructions yet.'}</p>
          {[false, true].map((down) => (
            <div key={String(down)} className="stack-small">
              <b>{down ? 'Directly affects' : 'Depends on'}</b>
              <div className="flex flex-wrap gap-2">
                {neighbours(chosen.id, down).map((n) => (
                  <button key={n.id} className="btn compact" onClick={() => choose(n)}>
                    {n.label}
                    <ArrowUpRight />
                  </button>
                ))}
                {neighbours(chosen.id, down).length === 0 && <span className="muted">None</span>}
              </div>
            </div>
          ))}
          <div className="actions">
            {edit && (
              <button className="btn" onClick={edit}>
                <PencilLine />
                Edit arrangements
              </button>
            )}
            {report && (
              <button
                className="btn primary"
                onClick={() => {
                  choose(null);
                  report(chosen.id);
                }}
              >
                <Zap />
                Report change
              </button>
            )}
          </div>
        </Modal>
      )}
      {help && (
        <Modal title="Reading the ripple graph" close={() => showHelp(false)}>
          <p>
            Each of the {event.nodes.length} arrangements is linked to the work it affects. A change to
            the venue can reach seating, guests and accessibility, for example.
          </p>
          <p>
            Choose an arrangement to see its dependencies. Drag the canvas to pan or use the zoom
            controls. The full graph includes a list view.
          </p>
          <p className="callout">
            Try simulating heavy rain to see which arrangements need attention before committing changes.
          </p>
        </Modal>
      )}
    </section>
  );
}
