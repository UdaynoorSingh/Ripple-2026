import { useState } from 'react';
import { ArrowRight, ArrowUpRight, CalendarClock, Check, ChevronDown, Clock3, GitBranch, RotateCcw, Timer, Waypoints } from 'lucide-react';
import type { Actions, Plan, State } from '../lib/types';
import { schedule, timeLabel } from '../lib/operations';

type Mode = 'approved' | 'pending' | 'test';

function pendingPlan(state: State) {
  const analysis = state.analysis;
  return analysis?.plans.find(p => p.id === analysis.planId && p.eligible) ??
    analysis?.plans.find(p => p.eligible);
}

function compute(state: State, plan?: Plan, scenario?: { id: string; minutes: number }) {
  try {
    const shifts = plan?.diffs?.timeline_shifts || [];
    return schedule(state.event.timeline_tasks || [], scenario || { shifts });
  } catch (err) {
    return (err as Error).message;
  }
}

type Result = ReturnType<typeof schedule>;

export function ScheduleSummary({ state, go }: Pick<Actions, 'state' | 'go'>) {
  const plan = pendingPlan(state);
  const result = compute(state, plan);
  if (typeof result === 'string') return (
    <button className="card schedule-glance" onClick={() => go('Timeline')}>
      <b>Review schedule <ArrowUpRight size={16} /></b><span>{result}</span>
    </button>
  );
  const { first, projectedFinish, overrun, changed, rows } = result;
  const span = projectedFinish - first;
  return (
    <button className="card schedule-glance" onClick={() => go('Timeline')} aria-label="Explore schedule impact">
      <span className="split"><b><CalendarClock size={18} />Schedule impact</b><ArrowUpRight size={17} /></span>
      <span className="glance-value">{timeLabel(projectedFinish)} <small>IST finish</small>
        {overrun > 0 && <em>+{overrun} min</em>}</span>
      <span className="glance-track" aria-hidden="true">
        {rows.map(row => <i key={row.id} className={row.shift ? 'shift' : ''}
          style={{ left: (row.projected - first) * 100 / span + '%', width: row.duration_min * 100 / span + '%' }} />)}
      </span>
      <span className="split"><span>{plan ? 'Pending' : 'Approved'} · {changed.length ? changed.length + (changed.length === 1 ? ' stage shifts' : ' stages shift') : rows.length + ' stages'}</span>
        <strong>Test a delay <ArrowRight size={14} /></strong></span>
    </button>
  );
}

function ScheduleChart({ result, focus, select }: { result: Result; focus: string; select: (id: string) => void }) {
  const { rows, first, projectedFinish } = result;
  const duration = projectedFinish - first;
  const interval = duration > 720 ? 180 * Math.ceil(duration / 1800) : duration > 240 ? 60 : 30;
  const start = Math.floor(first / interval) * interval;
  const end = Math.ceil(projectedFinish / interval) * interval;
  const range = end - start;
  const percent = (minutes: number) => minutes * 100 / range + '%';
  const steps = Math.round(range / interval);
  const ticks = Array.from({ length: steps + 1 }, (_, i) => start + i * interval);
  return (
    <div className="schedule-table">
      <div className="schedule-line schedule-axis">
        <span>Ceremony stage</span>
        <div className="time-axis">
          {ticks.map((t, i) => <span key={t} style={{ left: percent(t - start) }}
            className={steps > 8 && i !== steps && (i % 2 !== 0 || i === steps - 1) ? 'skip-hour' : ''}>
            {timeLabel(t).split(' ')[0]}</span>)}
        </div>
        <span>Start · IST</span><span>Shift</span>
      </div>
      {rows.map((row, i) => (
        <button key={row.id} className="schedule-line stage-row" aria-pressed={row.id === focus}
          aria-label={row.title + ', starts ' + timeLabel(row.projected) + ', ' + row.shift + ' minute delay'}
          onClick={() => select(row.id)}>
          <span className="stage-name">
            <span className="stage-index">{String(i + 1).padStart(2, '0')}</span>
            <span><b>{row.title}</b><small>{row.duration_min} min · {row.slack ? row.slack + ' min buffer' : 'No buffer'}</small></span>
          </span>
          <span className="stage-track" style={{ backgroundSize: percent(interval) + ' 100%' }} aria-hidden="true">
            {row.shift > 0 && <span className="stage-before" style={{
              left: percent(row.start - start), width: percent(row.duration_min) }} />}
            <span className={'stage-block' + (row.shift ? ' shifted' : '')}
              style={{ left: percent(row.projected - start), width: percent(row.duration_min) }} />
          </span>
          <span className="stage-time">{timeLabel(row.projected)}
            {row.shift > 0 && <s>{timeLabel(row.start)}</s>}
          </span>
          {row.shift ? <span className="stage-change">+{row.shift}m</span> :
            <span className="stage-same"><Check size={15} /><span>On time</span></span>}
        </button>
      ))}
      <div className="schedule-key">
        <span><i />On schedule</span><span><i />Delayed</span><span><i />Original time</span>
        <span>Choose a stage to inspect its buffer</span>
      </div>
    </div>
  );
}

export function Schedule({ state, go, triggerWinter, busy }: Pick<Actions, 'state' | 'go' | 'triggerWinter' | 'busy'>) {
  const tasks = state.event.timeline_tasks || [];
  const plan = pendingPlan(state);
  const initial = plan?.diffs?.timeline_shifts[0];
  const [view, setView] = useState<Mode>(initial ? 'pending' : 'approved');
  const [target, setTarget] = useState(initial?.id || tasks.find(t => t.id === 'dinner')?.id || tasks[0]?.id || '');
  const [amount, setAmount] = useState(initial ? Math.min(initial.shift_min, 180) : 45);
  const mode = view === 'pending' && !plan ? 'approved' : view;
  const id = tasks.some(t => t.id === target) ? target : tasks[0]?.id || '';
  const test = mode === 'test';
  const result = compute(state, mode === 'pending' ? plan : undefined, test ? { id, minutes: amount } : undefined);
  if (typeof result === 'string') return <section className="card section stack">
    <h2>Schedule impact</h2><p className="warning-box" role="alert">{result}</p>
    <button className="btn" onClick={() => go('Event builder')}>Review event</button>
  </section>;
  const selected = result.byId.get(id)!;
  const change = (minutes: number) => { setView('test'); setAmount(minutes); };
  const modes: [Mode, string][] = [['approved', 'Approved'], ['pending', 'Pending plan'], ['test', 'Test a delay']];
  const next = selected.children.map(child => result.byId.get(child)!)
    .sort((a, b) => a.start - b.start)[0];
  const canPreview = test && amount > 0;
  return (
    <section className="card schedule-panel">
      <div className="split schedule-header">
        <div>
          <h2>Schedule impact</h2>
          <p className="muted">{test ? 'Preview only · Based on the approved schedule' : mode === 'pending' ?
            'Pending · ' + plan?.title + ' · Awaiting approval' : 'Approved schedule · Version ' + state.version}</p>
        </div>
        <div className="tabs" role="group" aria-label="Schedule view">
          {modes.filter(([key]) => key !== 'pending' || plan).map(([key, label]) =>
            <button key={key} aria-pressed={key === mode} onClick={() => setView(key)}>{label}</button>)}
        </div>
      </div>
      <div className="schedule-metrics" aria-live="polite" aria-atomic="true">
        <div><Clock3 /><span>Expected finish</span>
          <b>{timeLabel(result.projectedFinish)} <small>IST</small>
            {result.overrun > 0 && <em>+{result.overrun} min</em>}</b></div>
        <div><Waypoints /><span>Stages delayed</span><b>{result.changed.length} <small>of {result.rows.length}</small></b></div>
        <div><Timer /><span>Approved buffer</span><b>{selected.slack} <small>min</small></b></div>
      </div>
      <div className="delay-tools">
        <label className="delay-select">Stage
          <select aria-label="Ceremony stage" value={id} onChange={e => setTarget(e.target.value)}>
            {result.rows.map(r => <option key={r.id} value={r.id}>{r.title}</option>)}
          </select>
        </label>
        <div className="delay-range">
          <label htmlFor="timeline-delay">Test delay <b>{test ? amount : selected.shift} min</b></label>
          <input id="timeline-delay" type="range" min={0} max={180} step={1}
            value={test ? amount : Math.min(180, selected.shift)}
            aria-valuetext={(test ? amount : Math.min(180, selected.shift)) + ' minutes'}
            onChange={e => change(Number(e.target.value))} />
        </div>
        <div className="delay-presets" role="group" aria-label="Delay presets">
          {[15, 30, 60].map(n => <button key={n} aria-pressed={test && amount === n}
            onClick={() => change(n)}>{n}m</button>)}
          <button aria-label="Reset delay" title="Reset delay" onClick={() => change(0)}><RotateCcw size={15} /></button>
        </div>
      </div>
      <ScheduleChart result={result} select={setTarget} focus={id} />
      <div className="schedule-explain">
        <div><b>{selected.title}</b>
          <p>{next ? (selected.free ? selected.free + ' min before ' + next.title + ' has to move.' :
            next.title + ' starts as soon as this stage ends.') : 'No later stage depends on this one.'}
            {' '}{selected.slack ? 'The finish can absorb up to ' + selected.slack + ' min of delay here.' :
              'A delay here pushes back the event finish.'}</p>
          {selected.depends_on.length > 0 && <small>Depends on {selected.depends_on.map(k => result.byId.get(k)!.title).join(' and ')}</small>}
        </div>
        {mode === 'pending' ? <button className="btn primary" onClick={() => go('Recovery plans')}>Review plans <ArrowRight /></button> :
          <button className="btn primary" disabled={busy || (test && !amount)} onClick={() => canPreview ?
            triggerWinter({ type: 'delay', taskId: id, amount }) : change(amount || 45)}>
            {test ? 'Preview recovery' : 'Try a ' + (amount || 45) + ' min delay'} <ArrowRight />
          </button>}
      </div>
      <details className="method-note">
        <summary><GitBranch size={16} />How the schedule is calculated <ChevronDown size={15} /></summary>
        <p>Topological sorting places prerequisites first. A forward pass starts each stage at the later of its scheduled time and the end of its last prerequisite. A backward pass finds the latest each stage can start without delaying the approved finish.</p>
        <p>The difference is its buffer, also called total float in the critical path method. A stage with zero float directly affects the finish. The calculation visits each stage and dependency a constant number of times, O(V + E). Times after midnight show a day offset.</p>
      </details>
    </section>
  );
}
