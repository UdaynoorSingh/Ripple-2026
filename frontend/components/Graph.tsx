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
import { ArrowUpRight, Plus, Minus, Scan, Info, Network, Rows3, PencilLine, Zap, Route, ArrowRight, ArrowLeft } from 'lucide-react';
import { traceImpact } from '../lib/operations';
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
const statusColors = { ok: '#9ebbb7', critical: '#dc6a63', warning: '#dda44a', resolved: '#159566' };
type MapNode = Node<{ arr: Arrangement; highlight: string }, 'arrangement'>;

function Item({ data: { arr, highlight } }: NodeProps<MapNode>) {
  return (
    <div
      className={'map-chip ' + arr.status + (arr.id === 'venue' ? ' root-node' : '') + highlight}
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

function MapCanvas({ event, choose, path }: { event: EventPlan; choose: (a: Arrangement) => void; path: string[] }) {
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
      const highlight = !path.length ? '' : path.includes(arr.id) ? ' on-path' : ' off-path';
      return {
        id: arr.id,
        type: 'arrangement',
        position: { x, y },
        data: { arr, highlight },
        ariaLabel: arr.label + ', ' + labels[arr.status],
      };
    });
    const edges: Edge[] = event.edges.map(([source, target], i) => {
      const [a, b] = direction(positions[source], positions[target]);
      const status = event.nodes.find((n) => n.id === target)!.status;
      const from = path.indexOf(source);
      const to = path.indexOf(target);
      const traced = from >= 0 && to >= 0 && Math.abs(from - to) === 1;
      return {
        source,
        target,
        id: 'e' + i,
        sourceHandle: 'out' + a,
        targetHandle: 'in' + b,
        type: 'default',
        animated: path.length ? false : status === 'critical' || status === 'warning',
        style: { stroke: traced ? '#06796d' : statusColors[status], strokeWidth: traced ? 3.6 : 1.8,
          opacity: !path.length || traced ? 1 : 0.26 },
      };
    });
    return { nodes, edges };
  }, [event, compact, path]);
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
  const [tracing, setTracing] = useState(false);
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [reverse, setReverse] = useState(false);
  const nodes = useMemo(() => new Map(event.nodes.map(n => [n.id, n])), [event.nodes]);
  const origin = nodes.has(start) ? start : event.nodes.find(n => n.status === 'critical')?.id || 'venue';
  const search = useMemo(() => traceImpact(event, origin, reverse), [event, origin, reverse]);
  const destination = search.distance.has(end) && end !== origin ? end : search.visited.at(-1);
  const path = useMemo(() => tracing ? search.pathTo(destination || origin) : [],
    [tracing, search, destination, origin]);
  const Arrow = reverse ? ArrowLeft : ArrowRight;
  const trace = (id: string) => {
    setStart(id);
    setEnd('');
    setReverse(!event.edges.some(([from]) => from === id) && event.edges.some(([, to]) => to === id));
    setTracing(true);
    choose(null);
  };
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
        <div className="graph-actions">
          {!expand && <button className="btn compact trace-toggle" aria-pressed={tracing}
            onClick={() => tracing ? setTracing(false) : trace(origin)}>
            <Route />{tracing ? 'Clear trace' : 'Trace impact'}
          </button>}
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
      {tracing && <div className="trace-panel">
        <div className="trace-controls">
          <label>Start at
            <select value={origin} onChange={e => { setStart(e.target.value); setEnd(''); }}>
              {event.nodes.map(n => <option key={n.id} value={n.id}>{n.label}</option>)}
            </select>
          </label>
          <div className="tabs" role="group" aria-label="Trace direction">
            <button aria-pressed={!reverse} onClick={() => { setReverse(false); setEnd(''); }}>Affects</button>
            <button aria-pressed={reverse} onClick={() => { setReverse(true); setEnd(''); }}>Depends on</button>
          </div>
          <label>Trace to
            <select value={destination || ''} onChange={e => setEnd(e.target.value)} disabled={!destination}>
              {!destination && <option value="">No linked arrangements</option>}
              {search.visited.map(id => <option key={id} value={id}>{nodes.get(id)!.label} · {search.distance.get(id)} {search.distance.get(id) === 1 ? 'step' : 'steps'}</option>)}
            </select>
          </label>
        </div>
        <div className="trace-result" aria-live="polite">
          {destination ? <>
            <div className="trace-chain">
              {path.map((id, i) => <span key={id}>{i > 0 && <Arrow size={15} />}
                <button onClick={() => choose(nodes.get(id)!)}>{nodes.get(id)!.label}</button></span>)}
            </div>
            <p>Shortest path · {path.length - 1} {path.length === 2 ? 'step' : 'steps'} · {search.visited.length} {reverse ? 'upstream' : 'downstream'} in total</p>
          </> : <p>No {reverse ? 'upstream' : 'downstream'} arrangements. Try the other direction or a different starting point.</p>}
        </div>
      </div>}
      {list ? (
        <div className="row-list">
          {event.nodes.map((n) => (
            <button key={n.id} className={path.includes(n.id) ? 'traced-item' : ''} onClick={() => choose(n)}>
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
          <MapCanvas event={event} choose={choose} path={path} />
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
            {!expand && <button className="btn" onClick={() => trace(chosen.id)}>
              <Route />Trace from here
            </button>}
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
          <p>Use Trace impact on the full graph to follow the shortest chain of links in either direction.
            Breadth-first search uses a queue and counts each reachable arrangement once, even if several paths lead to it.</p>
          <p className="callout">
            Try simulating heavy rain to see which arrangements need attention before committing changes.
          </p>
        </Modal>
      )}
    </section>
  );
}
