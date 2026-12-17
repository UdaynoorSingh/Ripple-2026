import { useState } from 'react';
import { History, ChevronRight, ShieldCheck, Clock3, ArrowRight } from 'lucide-react';
import { api, stamp, money } from '../lib/api';
import type { Actions, Check, State, Version, EventPlan } from '../lib/types';
import { Modal, Checks, Badge } from './Shared';
function compare(previous: EventPlan, current: EventPlan) {
  const result: string[][] = [];
  const fields = [
    'name',
    'venue',
    'city',
    'date',
    'time',
    'guests',
    'budget',
    'minutes',
    'capacity',
    'indoorCapacity',
    'resources',
    'unavailable',
    'accessible',
  ] as const;
  for (const key of fields) {
    if (String(previous[key]) !== String(current[key]))
      result.push([
        key === 'indoorCapacity' ? 'Indoor capacity' : key,
        String(previous[key]) || 'None',
        String(current[key]) || 'None',
      ]);
  }
  for (const id of new Set([...previous.nodes, ...current.nodes].map((n) => n.id))) {
    const display = (e: EventPlan) => {
      const n = e.nodes.find((n) => n.id === id);
      if (!n) return 'Absent';
      const deps = e.edges
        .filter((edge) => edge[1] === n.id)
        .map((edge) => edge[0])
        .join(', ');
      return n.label + ' · ' + n.detail + (deps ? ' (depends on ' + deps + ')' : '');
    };
    const a = display(previous),
      b = display(current);
    if (a !== b) result.push([current.nodes.find((n) => n.id === id)?.label || id, a, b]);
  }
  return result;
}
export default function Timeline({ state, busy, setState, run, notify }: Actions) {
  const [target, setTarget] = useState<Version>();
  const [checks, validate] = useState<Check[]>();
  const [against, setAgainst] = useState(state.version);
  const close = () => {
    setTarget(undefined);
    validate(undefined);
  };
  const other = state.versions.find((v) => v.version === against);
  const rows = target && other ? compare(target.event, other.event) : [];
  const restore = (confirm: boolean) =>
    run(async () => {
      const response = await api<{ checks: Check[]; state?: State }>('/restore', {
        version: target!.version,
        revision: state.revision,
        confirm,
      });
      if (response.state) {
        setState(response.state);
        notify('Arrangements restored as version ' + response.state.version);
        close();
      } else validate(response.checks);
    });
  const tasks = state.event.timeline_tasks || [];
  const pendingShifts =
    state.analysis?.plans.find((p) => p.eligible)?.diffs?.timeline_shifts || [];

  return (
    <>
      {tasks.length > 0 && (
        <section className="card">
          <div className="panel-title">
            <div>
              <h2>Ceremony dependency timeline</h2>
              <p className="muted mt-1">
                Coupled tasks propagate delays automatically along dependency edges.
              </p>
            </div>
            <Clock3 />
          </div>
          <div className="row-list">
            {tasks.map((task) => {
              const shift = pendingShifts.find((s) => s.id === task.id);
              const badgeStatus = shift ? 'warning' : task.status;
              return (
                <div key={task.id}>
                  <span className="avatar">{task.start_time}</span>
                  <div className="grow">
                    <b>{task.title}</b>
                    <p className="muted">
                      {task.duration_min} min ·{' '}
                      {task.depends_on.length
                        ? 'Depends on: ' + task.depends_on.join(', ')
                        : 'Root arrival cue'}
                    </p>
                    {shift && (
                      <p className="mt-1 flex items-center gap-1" style={{ color: '#915509' }}>
                        Pending shift: {shift.before_time} <ArrowRight size={13} />{' '}
                        <b>{shift.after_time} IST</b> (+{shift.shift_min}m)
                      </p>
                    )}
                  </div>
                  <Badge status={badgeStatus} />
                </div>
              );
            })}
          </div>
        </section>
      )}
      <section className="card">
      <div className="panel-title">
        <div>
          <h2>Event history</h2>
          <p className="muted mt-1">
            Inspect decisions, compare versions or restore earlier arrangements.
          </p>
        </div>
        <History />
      </div>
      <div className="row-list">
        {state.versions
          .slice()
          .reverse()
          .map((v) => (
            <button
              key={v.version}
              onClick={() => {
                setTarget(v);
                setAgainst(v.version === state.version ? Math.max(1, v.version - 1) : state.version);
              }}
            >
              <span className="avatar">v{v.version}</span>
              <div className="grow">
                <b>{v.title}</b>
                <p className="muted">
                  {stamp(v.createdAt)} · {v.event.guests} guests · {money(v.event.budget)} available
                </p>
              </div>
              {state.version === v.version && <span className="badge ok">Current</span>}
              <ChevronRight />
            </button>
          ))}
      </div>
      {target && (
        <Modal title={'Version ' + target.version + ' · ' + target.title} wide close={close}>
          <p>
            {target.event.name} · {target.event.venue} · {target.event.date} at {target.event.time} IST
          </p>
          {target.plan && (
            <details>
              <summary>
                {target.plan.title} · {money(target.plan.cost)} · {target.plan.minutes} min
              </summary>
              <p className="my-3">{target.plan.summary}</p>
              <Checks checks={target.plan.checks} />
            </details>
          )}
          {state.versions.length > 1 ? (
            <>
              <label className="field">
                Compare with
                <select value={against} onChange={(e) => setAgainst(Number(e.target.value))}>
                  {state.versions
                    .filter((v) => v.version !== target.version)
                    .map((v) => (
                      <option key={v.version} value={v.version}>
                        Version {v.version} · {v.title}
                      </option>
                    ))}
                </select>
              </label>
              {rows.length ? (
                <div className="comparison">
                  <div>
                    <b>Change</b>
                    <b>v{target.version}</b>
                    <b>v{against}</b>
                  </div>
                  {rows.map(([field, a, b], i) => (
                    <div key={i}>
                      <b>{field}</b>
                      <span>{a}</span>
                      <span>{b}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <p>No arrangement changes between these versions.</p>
              )}
            </>
          ) : (
            <div className="row-list">
              {target.event.nodes.map((n) => (
                <div key={n.id}>
                  <div>
                    <b>{n.label}</b>
                    <p>{n.detail}</p>
                  </div>
                </div>
              ))}
            </div>
          )}
          {target.version !== state.version && (
            <>
              <p className="callout">
                Restoring creates a new version, clears active reports and keeps your remaining budget,
                time, resource availability and access constraints. Previous spending is not refunded.
              </p>
              {checks && <Checks checks={checks} />}
              <button
                className="btn primary"
                disabled={busy || checks?.some((c) => !c.passed)}
                onClick={() => restore(Boolean(checks))}
              >
                <ShieldCheck />
                {checks ? 'Confirm restore' : 'Validate restore'}
              </button>
            </>
          )}
        </Modal>
      )}
    </section>
    </>
  );
}
