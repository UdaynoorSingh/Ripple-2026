import { useState } from 'react';
import {
  ArrowRight,
  ArrowUpRight,
  Sparkles,
  ShieldCheck,
  CloudRain,
  CloudFog,
  Users,
  UserRoundX,
  Clock3,
  Wallet,
  Pencil,
  FlaskConical,
  Zap,
  Check,
  CheckCircle2,
  XCircle,
  ThermometerSnowflake,
  UserPlus,
  Bot,
  Send,
  type LucideIcon,
} from 'lucide-react';
import { isCloud } from '../lib/auth';
import { api, disruptionName, money } from '../lib/api';
import type { Actions, Analysis, Disruption, State, Plan, CouncilStep } from '../lib/types';
import { Modal, Checks, Tile } from './Shared';
import Graph from './Graph';
import { WeatherWatch } from './Overview';

type Kind = Disruption['type'];
const kinds: Kind[] = [
  'fog_delay',
  'cold_wave',
  'vip_surge',
  'rain',
  'fog',
  'guests',
  'vendor',
  'delay',
  'budget',
  'custom',
];
const icons: Record<Kind, LucideIcon> = {
  fog_delay: CloudFog,
  cold_wave: ThermometerSnowflake,
  vip_surge: UserPlus,
  rain: CloudRain,
  fog: CloudFog,
  guests: Users,
  vendor: UserRoundX,
  delay: Clock3,
  budget: Wallet,
  custom: Pencil,
};
const amounts: Partial<Record<Kind, [string, number, number]>> = {
  fog_delay: ['Train delay (minutes)', 115, 1440],
  cold_wave: ['Outdoor temperature below 8°C', 5, 7],
  vip_surge: ['Additional VIP guests', 25, 500],
  guests: ['Additional guests', 25, 10000],
  budget: ['Budget reduction (%)', 20, 100],
  delay: ['Delay (minutes)', 120, 1440],
};
type Scenario = { simulate: boolean; disruption: Disruption };

export function Report({
  actions,
  scenario,
  close,
  preview,
}: {
  actions: Actions;
  scenario: Scenario;
  close: () => void;
  preview: (a: Analysis) => void;
}) {
  const { state, busy, run, reload, go } = actions;
  const { simulate, disruption } = scenario;
  const [type, change] = useState<Kind>(disruption.type);
  const [note, setNote] = useState(disruption.note || '');
  const field = amounts[type];
  const [choice, choose] = useState(disruption.nodeId || 'catering');
  const options =
    type === 'vendor'
      ? state.event.nodes.filter((n) => state.stakeholders.some((s) => s.nodeId === n.id))
      : state.event.nodes;
  return (
    <Modal title={simulate ? 'Simulate a change' : 'Report disruption'} close={close}>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          const payload: Disruption = { type, note };
          if (field) payload.amount = Number(form.get('amount'));
          if (['vendor', 'custom'].includes(type)) payload.nodeId = choice;
          run(async () => {
            const a = await api<Analysis>('/disrupt', {
              disruption: payload,
              revision: state.revision,
              simulate: simulate || !!state.analysis,
            });
            if (simulate || state.analysis) preview(a);
            else {
              await reload();
              go('Recovery plans');
            }
            close();
          });
        }}
      >
        <p className="muted">
          {simulate
            ? 'Test a winter scenario without changing the event or contacting stakeholders.'
            : 'Compare two checked recovery plans. Your live event stays untouched until approval.'}
        </p>
        <div className="options">
          {kinds.map((k) => {
            const Icon = icons[k];
            return (
              <button
                type="button"
                aria-pressed={type === k}
                key={k}
                onClick={() => {
                  change(k);
                  choose(k === 'vendor' ? 'catering' : 'venue');
                }}
              >
                <Icon />
                {disruptionName[k]}
                {type === k && <Check />}
              </button>
            );
          })}
        </div>
        {field && (
          <label className="field" key={type}>
            {field[0]}
            <input
              type="number"
              required
              name="amount"
              defaultValue={disruption.type === type ? disruption.amount ?? field[1] : field[1]}
              min={type === 'cold_wave' ? -20 : 1}
              max={field[2]}
            />
          </label>
        )}
        {['custom', 'vendor'].includes(type) && (
          <label className="field">
            Affected arrangement
            <select value={choice} onChange={(e) => choose(e.target.value)}>
              {options.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.label}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="field">
          Details (optional)
          <textarea
            placeholder="What does the team need to know?"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={500}
          />
        </label>
        {!simulate && state.analysis && (
          <p className="warning-box">
            The current report stays saved. Preview this change first, then choose whether to replace it.
          </p>
        )}
        <div className="actions">
          <button type="button" className="btn" disabled={busy} onClick={close}>
            Cancel
          </button>
          <button className="btn primary" disabled={busy}>
            {simulate ? <FlaskConical /> : <Zap />}
            {busy ? 'Solving…' : simulate ? 'Simulate impact' : state.analysis ? 'Preview report' : 'Analyse & Triage'}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function StartRecovery({
  simulate,
  actions,
  planner = false,
}: {
  simulate: boolean;
  actions: Actions;
  planner?: boolean;
}) {
  const { report, triggerWinter } = actions;
  return (
    <div className="overview-cols">
      <section className="card section stack">
        <div className="feature-icon">{simulate ? <FlaskConical /> : <ShieldCheck />}</div>
        <h2>
          {simulate
            ? 'What if winter weather hits?'
            : planner
              ? 'No plans awaiting approval'
              : 'No active disruption'}
        </h2>
        <p className="muted">
          {simulate
            ? 'Experiment with a copy of the 300-guest Udaipur event. Compare cost, churn, and constraint checks.'
            : 'Choose a disruption to compare recovery plans.'}
        </p>
        <div className="options">
          {kinds.slice(0, 6).map((k) => {
            const Icon = icons[k];
            return (
              <button
                key={k}
                onClick={() =>
                  !simulate && (k === 'fog_delay' || k === 'cold_wave' || k === 'vip_surge')
                    ? triggerWinter({ type: k })
                    : report(simulate, { type: k })
                }
              >
                <Icon />
                {disruptionName[k]}
                <ArrowUpRight />
              </button>
            );
          })}
        </div>
      </section>
      <WeatherWatch {...actions} />
    </div>
  );
}

export function Impact({
  analysis,
  actions,
  sim,
  discard,
  view,
}: {
  analysis: Analysis;
  actions: Actions;
  sim: boolean;
  discard: () => void;
  view: () => void;
}) {
  const { busy } = actions;
  const { disruption: d, event, affected, plans, agent } = analysis;
  const critical = event.nodes.filter((n) => n.status === 'critical');
  return (
    <>
      <section className="card section stack">
        <div className="split">
          <div>
            <div className="overline">{sim ? 'What-if simulation' : 'Active disruption'}</div>
            <h2>
              {analysis.incident ? d.note : disruptionName[d.type]}
              {!analysis.incident && d.amount !== undefined
                ? ' · ' +
                  d.amount +
                  (d.type === 'budget' ? '%' : d.type === 'cold_wave' ? '°C' : d.type.includes('delay') ? ' min' : '')
                : ''}
            </h2>
          </div>
          <div className="actions">
            <button disabled={busy} className="btn" onClick={discard}>
              {sim ? 'Discard simulation' : 'Dismiss report'}
            </button>
            <button className="btn primary" onClick={view}>
              Compare {plans.length} plans <ArrowRight />
            </button>
          </div>
        </div>
        {agent && (
          <div className="callout">
            <b>Council summary ·</b> {agent.executive_summary}
          </div>
        )}
        <p>
          {affected.length} of {event.nodes.length} arrangements affected. {critical.length} critical{' '}
          {critical.length === 1 ? 'conflict' : 'conflicts'} involving{' '}
          {critical.map((n) => n.label).join(', ')}.
        </p>
        {sim && (
          <div className="callout split">
            Your approved event is unchanged.
            <PreviewAction actions={actions} analysis={analysis} />
          </div>
        )}
      </section>
      <Graph event={event} />
    </>
  );
}

const sortModes = [
  'Planner order',
  'Minimum cost',
  'Minimum disruption',
  'Fastest recovery',
  'Maximum guest comfort',
];
const risk = { Low: 0, Medium: 1, High: 2 };
function score(p: Plan, mode: number) {
  return [0, p.cost, p.affected, p.minutes, risk[p.risk] * 100001 + p.affected][mode];
}

export function CouncilFeed({ steps }: { steps: CouncilStep[] }) {
  return (
    <ol className="council-feed" aria-live="polite">
      {steps.map((s) => (
        <li key={s.step}>
          <span>{s.step}</span>
          <div>
            <div className="step-heading">
              <b>[{s.agent}]</b> <code>{s.tool}()</code>
              <time dateTime={s.timestamp}>{new Date(s.timestamp).toLocaleTimeString('en-GB', {timeZone:'Asia/Kolkata'})} IST</time>
            </div>
            <p>{s.summary}</p>
            {s.runtime && <small className="step-runtime">{s.runtime} · {s.duration_ms} ms</small>}
            {s.advice && <p className="muted">Bedrock · {s.advice}</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}

function PlanPicker({ choices, active, choose }: { choices: Plan[]; active: Plan; choose: (id: string) => void }) {
  return (
    <fieldset className="policy-options">
      <legend className="sr-only">Choose a recovery plan</legend>
      {choices.map((p) => (
        <label key={p.id} className={active.id === p.id ? 'chosen' : ''}>
          <span className="choice-title">
            <input type="radio" name="strategy" value={p.id} checked={active.id === p.id} onChange={() => choose(p.id)} />
            <strong>{p.title}</strong>
          </span>
          <span className={'check-count ' + (p.eligible ? 'passed' : 'blocked')}>
            {p.eligible ? <CheckCircle2 size={14}/> : <XCircle size={14}/>}
            {p.eligible ? p.checks.length + ' checks passed' : 'Approval blocked'}
          </span>
          <dl>
            {[
              ['Seats assigned', p.moved_guests],
              ['Unchanged', p.unchanged_guests],
              ['Max. delay', p.delay_minutes + ' min'],
              ['Comfort', p.comfort_score + '/100'],
              ['Cost impact', money(p.cost_impact ?? p.cost)],
              ['Violations', p.violations?.length ?? 0],
            ].map(([title, value]) => <div key={title}><dt>{title}</dt><dd>{value}</dd></div>)}
          </dl>
        </label>
      ))}
    </fieldset>
  );
}

function Drafts({ plan }: { plan: Plan }) {
  const leads = plan.stakeholder_packets || [];
  const guests = plan.guest_packets || [];
  const drafts = [
    ...guests.map((p) => ({ ...p, key: 'g-' + p.guest_id, label: p.guest_id })),
    ...leads.map((p) => ({ ...p, key: 's-' + p.stakeholder_id, label: p.role })),
  ];
  const [recipient, setRecipient] = useState('');
  const firstLead = drafts[guests.length];
  const draft = drafts.find((item) => item.key === recipient) || drafts.find((item) => item.key === 'g-G001') || firstLead || drafts[0];
  if (!draft) return null;
  return (
    <section className="draft-preview stack-small">
      <div className="split">
        <h3>Alert preview</h3><span className="muted">{leads.length} leads · {guests.length} guests</span>
      </div>
      <select aria-label="Preview recipient" value={draft.key} onChange={(e) => setRecipient(e.target.value)}>
        {drafts.map((item) => <option value={item.key} key={item.key}>{item.name} · {item.label}</option>)}
      </select>
      <p>{draft.en}</p><p lang="hi">{draft.hi}</p>
    </section>
  );
}

function seatChanges(plan: Plan | undefined, total: number, original: number) {
  const added = plan?.diffs?.new_guests ?? Math.max(0, total - original);
  return { added, moved: Math.max(0, (plan?.diffs?.guests_moved_count ?? 0) - added) };
}

function TradeOff({ choices, active, budget, total, original }: {
  choices: Plan[]; active: Plan; budget: number; total: number; original: number;
}) {
  const other = choices.find(p => p.id !== active.id);
  if (!other || !active.diffs) return null;
  const outside = Object.values(active.diffs.zone_counts)
    .filter(z => z.kind === 'OUTDOOR_EXPOSED').reduce((sum, z) => sum + z.after, 0);
  const cost = active.cost - other.cost;
  const gain = Math.round(((active.comfort_score || 0) - (other.comfort_score || 0)) * 10) / 10;
  const { added, moved } = seatChanges(active, total, original);
  const setup = active.minutes + ' min setup';
  return (
    <div className={'decision-note' + (active.eligible ? '' : ' blocked')} aria-live="polite">
      <div className="split">
        <b>{active.eligible ? money(budget - active.cost) + ' left in reserve' : 'Resolve failed checks first'}</b>
        <span>{setup}</span>
      </div>
      {active.eligible && <>
        <p>{added > 0 ? added + ' new guests · ' : ''}{moved} existing guests reseated · {outside} outdoors</p>
        <p>{!other.eligible ? 'The other strategy is blocked.' : (
          (cost === 0 ? 'Same cost' : money(Math.abs(cost)) + (cost > 0 ? ' more' : ' less')) +
          ' than ' + other.title + ' · ' + (gain === 0 ? 'same comfort score' :
          (gain > 0 ? '+' : '−') + Math.abs(gain) + ' comfort points')
        )}</p>
      </>}
    </div>
  );
}

function PreviewAction({ actions, analysis, selected }: { actions: Actions; analysis: Analysis; selected?: string }) {
  const [confirm, ask] = useState(false);
  const pending = actions.state.analysis;
  const publish = () => { ask(false); actions.publishPreview(analysis, selected); };
  return <>
    <button className="btn primary" disabled={actions.busy} onClick={() => pending ? ask(true) : publish()}>
      Use this report <ArrowRight />
    </button>
    {confirm && pending && <Modal title="Replace the pending report?" close={() => ask(false)}>
      <p>This replaces the pending plans for <b>{pending.disruption.note || disruptionName[pending.disruption.type]}</b>.
        Your approved seating, schedule and budget stay unchanged until approval.</p>
      <div className="actions">
        <button className="btn" onClick={() => ask(false)}>Keep current report</button>
        <button className="btn primary" disabled={actions.busy} onClick={publish}>Replace report</button>
      </div>
    </Modal>}
  </>;
}


export function Planner({
  actions,
  analysis,
  sim,
  back,
  preferred,
}: {
  actions: Actions;
  analysis: Analysis;
  sim: boolean;
  back: () => void;
  preferred?: string;
}) {
  const { state, setState, run, busy, go, notify } = actions;
  const [order, sort] = useState(0);
  const [selected, select] = useState<string | null>(null);
  const [confirm, ask] = useState(false);
  const { disruption, plans, event, agent } = analysis;
  const choices = plans.filter((p) => p.plan_variant);
  const [strategy, choose] = useState(preferred || analysis.planId);
  const recommended = choices.find((p) => p.id === strategy) || plans.find((p) => p.eligible) || plans[0];
  const plan = plans.find((p) => p.id === selected);
  const seats = seatChanges(plan, event.guests, state.event.guests);
  const close = () => {
    select(null);
    ask(false);
  };
  const sorted = plans.filter((p) => !p.plan_variant).sort((a, b) =>
    order === 0 ? 0 : Number(b.eligible) - Number(a.eligible) || score(a, order) - score(b, order),
  );
  const approve = (p: Plan) =>
    run(async () => {
      const s = await api<State>('/approve/' + encodeURIComponent(p.id), {
        revision: state.revision,
      });
      setState(s);
      close();
      go('Overview');
      notify('Version ' + s.version + ' approved. Guest passes and assignments updated.');
    });

  return (
    <>
      <section className="card section stack">
        <div className="split">
          <div>
            <button onClick={back} className="text-btn">
              ← Impact graph
            </button>
            <h2 className="mt-2">
              {analysis.incident ? 'Incident response' : disruptionName[disruption.type]}
              {sim ? ' · Simulation' : ''}
            </h2>
          </div>
          <span className="badge ok">{agent?.source === 'strands-bedrock' ? 'Strands + Bedrock' :
            agent?.tool_calls ? 'Strands SDK · Local' : 'Local planner'}</span>
        </div>
        {analysis.incident && <p className="report-summary">
          {disruption.note}
          <strong>{[analysis.incident.vendor, analysis.incident.zone, analysis.incident.arrival_leg,
            analysis.incident.timeline_node,
            analysis.incident.delay_minutes ? '+' + analysis.incident.delay_minutes + ' min' : '',
            analysis.incident.guest_delta ? '+' + analysis.incident.guest_delta + ' guests' : '',
          ].filter(Boolean).join(' · ')}</strong>
        </p>}
        <div className="meta">
          {analysis.ml_risk && <span><Sparkles /> {analysis.ml_risk.temperature_c}°C · {analysis.ml_risk.scenario_override ? 'Scenario' :
            analysis.ml_risk.source === 'open-meteo-live' ? 'Live forecast' : 'Fallback'}</span>}
          <span>{money(event.budget)} reserve</span>
          <span>{analysis.execution_ms ?? recommended?.execution_ms} ms solve</span>
          <span>{event.guests} guests</span>
        </div>

        {choices.length > 0 && <PlanPicker choices={choices} active={recommended} choose={choose} />}
        <TradeOff choices={choices} active={recommended} budget={event.budget} total={event.guests} original={state.event.guests} />
        <div className="choice-detail stack-small">
          <p><b>{recommended.title}</b> · {recommended.summary}</p>
          {recommended.violations?.map((v) => <p key={v} className="error">{v}</p>)}
          <div className="split">
            <button className="text-btn" onClick={() => select(recommended.id)}><ShieldCheck /> Review checks</button>
            {sim && <PreviewAction analysis={analysis} actions={actions} selected={recommended.id} />}
            {!sim && <button className="btn primary" disabled={busy || !recommended.eligible}
              onClick={() => { select(recommended.id); ask(true); }}>
              <Send />{recommended.eligible ? (isCloud ? 'Approve & Broadcast via SNS' : 'Approve plan') : 'Approval blocked'}
            </button>}
          </div>
        </div>
        {analysis.council_trace && (
          <div className="strands-box stack-small">
            <div className="split">
              <h3 className="flex items-center gap-2"><Bot size={18}/> Council activity</h3>
              {!!agent?.tool_calls && <span className="badge ok">{agent.tool_calls} Strands tool calls</span>}
            </div>
            {agent?.tool_calls && agent.source !== 'strands-bedrock' ?
              <p className="muted">AWS Strands runs the tools. Python checks every plan. {isCloud ? 'Bedrock advice unavailable.' : 'Local demo · No cloud calls.'}</p> : null}
            <CouncilFeed steps={analysis.council_trace} />
          </div>
        )}
        <Drafts plan={recommended} key={recommended.id} />
        {recommended?.diffs && (
          <details open>
            <summary>
              Before and after · {recommended.diffs.guests_moved_count} seats assigned,{' '}
              {recommended.diffs.unchanged_guests} unchanged
            </summary>
            <div className="diff-grid mt-3">
              <div>
                <h3 className="mb-2">Zone Occupancy & Heaters</h3>
                <table className="diff-table">
                  <thead>
                    <tr>
                      <th>Zone</th>
                      <th>Before</th>
                      <th>After</th>
                      <th>Cap</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(recommended.diffs.zone_counts).map(([id, z]) => (
                      <tr key={id}>
                        <td>
                          <b>{id}</b> <small className="muted">({z.kind === 'INDOOR_HEATED' ? 'Heated' : 'Outdoor'})</small>
                        </td>
                        <td>{z.before}</td>
                        <td>
                          <b>{z.after}</b>
                        </td>
                        <td>{z.max_capacity}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="stack-small">
                <h3>Constraint & Timeline Verification</h3>
                <p className="muted">
                  {recommended.diffs.exclude_pairs_verified} rival pairs checked ·{' '}
                  {recommended.diffs.elderly_wheelchair_indoor} older and wheelchair guests indoors
                  {recommended.diffs.heater_kw !== undefined &&
                    ` · ${recommended.diffs.heater_kw}/${recommended.diffs.available_kw} kW heater power`}
                </p>
                {recommended.diffs.shuttle_updates.map((s) => (
                  <div key={s.id} className="callout">
                    <b>{s.id}</b> ({s.train_leg}): {s.before_time} → <b>{s.after_time} IST</b> · {s.vans}{' '}
                    × {s.max_seats}-seat vans
                    {s.fog_buffer_min > 0 ? ` (+${s.fog_buffer_min}m fog buffer)` : ''}
                  </div>
                ))}
                {recommended.diffs.timeline_shifts.map((t) => (
                  <div key={t.id} className="callout">
                    <b>{t.title}:</b> {t.before_time} → <b>{t.after_time} IST</b> (+{t.shift_min}m)
                  </div>
                ))}
                {recommended.diffs.guests_moved_sample.length > 0 && (
                  <div className="muted">
                    Sample moves:{' '}
                    {recommended.diffs.guests_moved_sample
                      .slice(0, 3)
                      .map((m) => `${m.name} (${m.from_zone}/${m.from_table} → ${m.to_zone}/${m.to_table})`)
                      .join(' · ')}
                  </div>
                )}
              </div>
            </div>
          </details>
        )}

        {analysis.message && <p className="warning-box">{analysis.message}</p>}
      </section>

      {sorted.length > 0 && <details className="other-options card section">
        <summary>Other recovery options ({sorted.length})</summary>
        <label className="field my-3">Sort by
          <select value={order} onChange={(e) => sort(Number(e.target.value))}>
            {sortModes.map((m, i) => <option key={m} value={i}>{m}</option>)}
          </select>
        </label>
      <div className="plan-grid">
        {sorted.map((p) => {
          const failures = p.checks.filter((c) => !c.passed);
          return (
            <section className="card section plan stack" key={p.id}>
              <div className="split">
                <span className={'badge ' + (p.eligible ? 'ok' : 'critical')}>
                  {p.eligible ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
                  {p.eligible ? 'Eligible · 0 Conflicts' : 'Blocked'}
                </span>
                {p.revisionOf && (
                  <span className="muted">
                    Revised from {plans.find((q) => q.id === p.revisionOf)?.title}
                  </span>
                )}
              </div>
              <div>
                <h2>{p.title}</h2>
                <p className="muted mt-2">{p.summary}</p>
              </div>
              <div className="metrics">
                {[
                  ['Extra cost', money(p.cost)],
                  ['Setup', p.minutes + ' min'],
                  [p.diffs ? 'Seats assigned' : 'Guests affected', p.diffs?.guests_moved_count ?? p.affected],
                  ['Risk', p.risk],
                ].map(([name, value]) => (
                  <div key={name}>
                    <span>{name}</span>
                    <b>{value}</b>
                  </div>
                ))}
              </div>
              <div className="grow">
                {failures.map((f) => (
                  <p key={f.name} className="error">
                    <b>{f.name}</b> · {f.detail}
                  </p>
                ))}
              </div>
              <button className="btn" onClick={() => select(p.id)}>
                <ShieldCheck />
                Review checks ({p.checks.length - failures.length}/{p.checks.length})<ArrowRight />
              </button>
            </section>
          );
        })}
      </div>

      </details>}

      {plan && (
        <Modal
          title={confirm ? (isCloud ? 'Approve & Broadcast ' : 'Approve ') + plan.title + '?' : 'Plan validation · ' + plan.title}
          close={close}
          wide
        >
          {confirm ? (
            <>
              <div className="approval-summary">
                <b>Changes in version {state.version + 1}</b>
                {seats.added > 0 && <span>New guests seated · {seats.added}</span>}
                {seats.moved > 0 && <span>Existing guests reseated · {seats.moved}</span>}
                {plan.diffs?.timeline_shifts.map(t => (
                  <div key={t.id}><span>{t.title}</span><strong>{t.before_time} → {t.after_time} IST</strong></div>
                ))}
                {plan.diffs?.shuttle_updates.map(s => (
                  <div key={s.id}><span>{s.train_leg} · {s.vans} vans</span><strong>{s.before_time} → {s.after_time} IST</strong></div>
                ))}
                <span>Reserve · {money(event.budget)} → {money(event.budget - plan.cost)}</span>
              </div>
              <p>{isCloud ? 'Ripple will request an S3 export, workflow completion and an SNS approval notice.'
                : 'Local mode saves a manifest on this computer. No messages will be sent.'}</p>
              <p className="callout">
                This plan uses {money(plan.cost)} from the reserve.
                Guest passes and team assignments update after approval.
              </p>
              <div className="actions">
                <button className="btn" onClick={() => ask(false)}>
                  Back
                </button>
                <button className="btn primary" disabled={busy} onClick={() => approve(plan)}>
                  <Send />
                  {isCloud ? 'Approve & Broadcast via SNS' : 'Confirm approval'}
                </button>
              </div>
            </>
          ) : (
            <>
              <p className="muted">
                Deterministic constraint verification completed in {plan.execution_ms ?? 5} ms.
              </p>
              <Checks checks={plan.checks} />
              <details>
                <summary>Review {Object.keys(plan.changes).length} updated arrangements</summary>
                <div className="row-list">
                  {Object.entries(plan.changes).map(([id, detail]) => (
                    <div key={id}>
                      <Tile id={id} />
                      <div>
                        <b>{event.nodes.find((n) => n.id === id)?.label}</b>
                        <p>{detail}</p>
                      </div>
                    </div>
                  ))}
                </div>
              </details>
              <div className="actions">
                <button className="btn" onClick={close}>
                  Close
                </button>
                {!sim && (
                  <button
                    disabled={!plan.eligible || busy}
                    className="btn primary"
                    onClick={() => ask(true)}
                  >
                    {plan.eligible ? (isCloud ? 'Approve & Broadcast via SNS' : 'Approve plan') : 'Approval blocked'}
                  </button>
                )}
              </div>
            </>
          )}
        </Modal>
      )}
    </>
  );
}
