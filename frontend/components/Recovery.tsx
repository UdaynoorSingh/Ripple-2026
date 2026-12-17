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
  type LucideIcon,
} from 'lucide-react';
import { api, disruptionName, money } from '../lib/api';
import type { Actions, Analysis, Disruption, State, Plan } from '../lib/types';
import { Modal, Checks, Tile } from './Shared';
import Graph from './Graph';
import { WeatherWatch } from './Overview';

type Kind = Disruption['type'];
const kinds: Kind[] = ['rain', 'fog', 'guests', 'vendor', 'delay', 'budget', 'custom'];
const icons: Record<Kind, LucideIcon> = {
  rain: CloudRain,
  fog: CloudFog,
  guests: Users,
  vendor: UserRoundX,
  delay: Clock3,
  budget: Wallet,
  custom: Pencil,
};
const amounts: Partial<Record<Kind, [string, number, number]>> = {
  guests: ['Additional guests', 100, 10000],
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
            const a = await api<Analysis>('/analyze', {
              disruption: payload,
              revision: state.revision,
              simulate,
            });
            if (simulate) preview(a);
            else {
              await reload();
              go('Disruptions');
            }
            close();
          });
        }}
      >
        <p className="muted">
          {simulate
            ? 'Test a scenario without changing the event or contacting stakeholders.'
            : 'Map the effects of this change and generate recovery plans. Your arrangements stay in place until you approve a plan.'}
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
              defaultValue={disruption.type === type ? disruption.amount || field[1] : field[1]}
              min="1"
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
            {busy ? 'Analysing…' : simulate ? 'Simulate impact' : 'Analyse impact'}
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
  const { report } = actions;
  return (
    <div className="overview-cols">
      <section className="card section stack">
        <div className="feature-icon">{simulate ? <FlaskConical /> : <ShieldCheck />}</div>
        <h2>
          {simulate
            ? 'What if something changes?'
            : planner
              ? 'No plans awaiting approval'
              : 'No active disruption'}
        </h2>
        <p className="muted">
          {simulate
            ? 'Experiment with a copy of your event. Compare the impact and the cost of different ways to recover.'
            : 'Choose a disruption to trace its effects and compare recovery plans. Your current arrangements stay in place until approval.'}
        </p>
        <div className="options">
          {kinds.map((k) => {
            const Icon = icons[k];
            return (
              <button key={k} onClick={() => report(simulate, { type: k })}>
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
  const { busy, report } = actions;
  const { disruption: d, event, affected, plans } = analysis;
  const critical = event.nodes.filter((n) => n.status === 'critical');
  return (
    <>
      <section className="card section stack">
        <div className="split">
          <div>
            <div className="overline">{sim ? 'What-if simulation' : 'Active disruption'}</div>
            <h2>
              {disruptionName[d.type]}
              {d.amount
                ? ' · ' + d.amount + (d.type === 'budget' ? '%' : d.type === 'delay' ? ' min' : '')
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
        {d.note && <p>{d.note}</p>}
        <p>
          {affected.length} of {event.nodes.length} arrangements affected. {critical.length} critical{' '}
          {critical.length === 1 ? 'conflict' : 'conflicts'} involving{' '}
          {critical.map((n) => n.label).join(' and ')}.
        </p>
        {sim && (
          <div className="callout split">
            Your approved event is unchanged.
            <button className="text-btn" onClick={() => report(false, d)}>
              Use as a report <ArrowRight />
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
  const { state, setState, run, busy, go, notify, report } = actions;
  const [order, sort] = useState(0);
  const [selected, select] = useState<string | null>(null);
  const [confirm, ask] = useState(false);
  const { disruption, plans, event } = analysis;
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
      const s = await api<State>('/approve', { revision: state.revision, planId: p.id });
      setState(s);
      close();
      go('Stakeholders');
      notify('Version ' + s.version + ' approved. Updated assignments are ready.');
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
        <div className="meta">
          <span>
            <Sparkles />
            {analysis.source === 'bedrock' ? 'Amazon Bedrock' : 'Local planner'}
          </span>
          <span>{money(event.budget)} available</span>
          <span>{event.minutes} min to recover</span>
          <span>{event.guests} guests</span>
        </div>
        {sim && (
          <div className="callout split">
            Only reported disruptions can be approved.
            <button className="text-btn" onClick={() => report(false, disruption)}>
              Use as a report <ArrowRight />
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
                  {p.eligible ? 'Eligible' : 'Blocked'}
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
                  ['Recovery', p.minutes + ' min'],
                  ['Guests affected', p.affected],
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
          title={confirm ? 'Approve ' + plan.title + '?' : 'Plan validation · ' + plan.title}
          close={close}
          wide
        >
          {confirm ? (
            <>
              <p>
                Version {state.version + 1} will update {Object.keys(plan.changes).length} arrangements
                and deduct {money(plan.cost)} from the recovery budget.
              </p>
              <p className="callout">
                Existing stakeholder links will show revised instructions. Affected teams will need to
                acknowledge their new assignments.
              </p>
              <div className="actions">
                <button className="btn" onClick={() => ask(false)}>
                  Back
                </button>
                <button className="btn primary" disabled={busy} onClick={() => approve(plan)}>
                  <Check />
                  Confirm approval
                </button>
              </div>
            </>
          ) : (
            <>
              <p className="muted">
                The Plan Validation Layer checks all seven constraints before approval.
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
                    {plan.eligible ? 'Approve plan' : 'Approval blocked'}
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
