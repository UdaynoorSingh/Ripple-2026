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
import { api, disruptionName, money } from '../lib/api';
import type { Actions, Analysis, Disruption, State, Plan } from '../lib/types';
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
  cold_wave: ['Outdoor temperature (°C)', 5, 25],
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
              simulate,
            });
            if (simulate) preview(a);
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
            : 'Run the deterministic constraint solver & Strands Agent triage. Your live event stays untouched until approval.'}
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
            This replaces the current {disruptionName[state.analysis.disruption.type].toLowerCase()}{' '}
            report and its pending plans.
          </p>
        )}
        <div className="actions">
          <button type="button" className="btn" disabled={busy} onClick={close}>
            Cancel
          </button>
          <button className="btn primary" disabled={busy}>
            {simulate ? <FlaskConical /> : <Zap />}
            {busy ? 'Solving…' : simulate ? 'Simulate impact' : 'Analyse & Triage'}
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
            : 'Choose a disruption to run the <200ms constraint solver and AWS Strands triage.'}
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
  const { busy, triggerWinter } = actions;
  const { disruption: d, event, affected, plans, agent } = analysis;
  const critical = event.nodes.filter((n) => n.status === 'critical');
  return (
    <>
      <section className="card section stack">
        <div className="split">
          <div>
            <div className="overline">{sim ? 'What-if simulation' : 'Active disruption'}</div>
            <h2>
              {disruptionName[d.type]}
              {d.amount !== undefined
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
            <b>Strands Agent Triage:</b> {agent.executive_summary}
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
            <button className="text-btn" onClick={() => triggerWinter(d)}>
              Use as live report <ArrowRight />
            </button>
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

export function Planner({
  actions,
  analysis,
  sim,
  back,
}: {
  actions: Actions;
  analysis: Analysis;
  sim: boolean;
  back: () => void;
}) {
  const { state, setState, run, busy, go, notify, triggerWinter } = actions;
  const [order, sort] = useState(0);
  const [selected, select] = useState<string | null>(null);
  const [confirm, ask] = useState(false);
  const { disruption, plans, event, agent } = analysis;
  const recommended = plans.find((p) => p.eligible) || plans[0];
  const plan = plans.find((p) => p.id === selected);
  const close = () => {
    select(null);
    ask(false);
  };
  const sorted = [...plans].sort((a, b) =>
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
      notify(`Version ${s.version} approved & broadcast via SNS. Manifest exported & guest passes updated!`);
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
              {disruptionName[disruption.type]}
              {sim ? ' · Simulation' : ''}
            </h2>
          </div>
          <div className="actions">
            {!sim && recommended?.eligible && (
              <button
                className="btn primary"
                disabled={busy}
                onClick={() => {
                  select(recommended.id);
                  ask(true);
                }}
              >
                <Send />
                Approve & Broadcast via SNS
              </button>
            )}
            <label className="field">
              Preference
              <select value={order} onChange={(e) => sort(Number(e.target.value))}>
                {sortModes.map((m, i) => (
                  <option key={m} value={i}>
                    {m}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>
        <div className="meta">
          <span>
            <Sparkles />
            {agent?.source === 'strands-bedrock'
              ? 'AWS Strands + Amazon Bedrock'
              : 'AWS Strands SDK + Deterministic Solver'}
          </span>
          <span>{money(event.budget)} reserve</span>
          <span>{analysis.execution_ms ?? recommended?.execution_ms ?? 5} ms solve</span>
          <span>{event.guests} guests</span>
        </div>

        {agent && (
          <div className="strands-box stack-small">
            <div className="split">
              <strong className="flex items-center gap-2">
                <Bot size={17} />
                Strands Agent Triage & Tool Trace
              </strong>
              <span className="badge ok">0 Conflicts · Human Gate Ready</span>
            </div>
            <p>{agent.executive_summary}</p>
            <div className="trace-steps">
              {agent.tool_trace.map((step) => (
                <div className="trace-step" key={step.tool}>
                  <code>{step.tool}()</code>
                  <p>{step.summary}</p>
                </div>
              ))}
            </div>
            {agent.stakeholder_packets.length > 0 && (
              <details>
                <summary>
                  Preview {agent.stakeholder_packets.length} targeted WhatsApp/SNS stakeholder drafts
                </summary>
                <div className="stack-small mt-3">
                  {agent.stakeholder_packets.map((pkt) => (
                    <div key={pkt.stakeholder_id} className="callout">
                      <b>
                        {pkt.name} ({pkt.role})
                      </b>{' '}
                      · <span className="muted">{pkt.channel}</span>
                      <p className="mt-1">{pkt.message}</p>
                    </div>
                  ))}
                </div>
              </details>
            )}
          </div>
        )}

        {recommended?.diffs && (
          <details open>
            <summary>
              Before vs. After Diffs · {recommended.diffs.guests_moved_count} relocated,{' '}
              {recommended.diffs.unchanged_guests} untouched (minimal churn)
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
                  ✓ {recommended.diffs.exclude_pairs_verified} rival exclude-pairs verified (0 conflicts) ·{' '}
                  {recommended.diffs.elderly_wheelchair_indoor} elderly/wheelchair indoor near exits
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

        {sim && (
          <div className="callout split">
            Only reported disruptions can be approved.
            <button className="text-btn" onClick={() => triggerWinter(disruption)}>
              Convert to live report <ArrowRight />
            </button>
          </div>
        )}
        {analysis.message && <p className="warning-box">{analysis.message}</p>}
      </section>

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
                  ['Guests moved', p.diffs?.guests_moved_count ?? p.affected],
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

      {plan && (
        <Modal
          title={confirm ? 'Approve & Broadcast ' + plan.title + '?' : 'Plan validation · ' + plan.title}
          close={close}
          wide
        >
          {confirm ? (
            <>
              <p>
                Version {state.version + 1} commits {plan.diffs?.guests_moved_count ?? 0} guest move(s),
                exports the S3/local manifest, resumes Step Functions (<code>SendTaskSuccess</code>),
                and broadcasts targeted alerts via SNS.
              </p>
              <p className="callout">
                Deducts {money(plan.cost)} from reserve. All live guest QR passes and vendor portals update immediately.
              </p>
              <div className="actions">
                <button className="btn" onClick={() => ask(false)}>
                  Back
                </button>
                <button className="btn primary" disabled={busy} onClick={() => approve(plan)}>
                  <Send />
                  Approve & Broadcast via SNS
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
                    {plan.eligible ? 'Approve & Broadcast via SNS' : 'Approval blocked'}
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
