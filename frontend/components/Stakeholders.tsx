import { useState, useEffect, useCallback } from 'react';
import {
  Link2,
  ShieldCheck,
  Copy,
  ArrowUpRight,
  Check,
  TriangleAlert,
  HandHelping,
  RefreshCw,
  Link2Off,
  UserPlus,
  QrCode,
  Flame,
  Snowflake,
  BusFront,
  PlaneLanding,
  Accessibility,
} from 'lucide-react';
import { Avatar, Brand, Badge, Modal } from './Shared';
import { stamp, clock, prettyDate, api } from '../lib/api';
import { isCloud } from '../lib/auth';
import type { Actions, Portal, Stakeholder, ResponseStatus, State, GuestPass } from '../lib/types';
import { Active } from './Overview';

function QrBadge({ value }: { value: string }) {
  // Deterministic 11x11 QR-like visual matrix seeded from payload characters.
  const cells: boolean[] = [];
  let hash = 2166136261;
  for (let i = 0; i < value.length; i++) {
    hash ^= value.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  for (let r = 0; r < 11; r++) {
    for (let c = 0; c < 11; c++) {
      const corner = (r < 3 && c < 3) || (r < 3 && c > 7) || (r > 7 && c < 3);
      if (corner) {
        const edge = r === 0 || c === 0 || r === 2 || c === 2 || r === 10 || c === 10 || r === 8 || c === 8;
        cells.push(edge || (r === 1 && c === 1) || (r === 1 && c === 9) || (r === 9 && c === 1));
      } else {
        const bit = ((hash ^ (r * 31 + c * 17)) >>> ((r + c) % 16)) & 1;
        cells.push(Boolean(bit));
      }
    }
  }
  return (
    <svg width="88" height="88" viewBox="0 0 11 11" aria-label="Guest QR Code" className="rounded-lg border border-teal-200 bg-white p-1.5">
      {cells.map((on, i) =>
        on ? <rect key={i} x={i % 11} y={Math.floor(i / 11)} width="0.92" height="0.92" fill="#153a39" /> : null,
      )}
    </svg>
  );
}

export function GuestPassCard({
  guestId: initialGuestId = 'G001',
  onUpdated,
  versionKey = 1,
}: {
  guestId?: string;
  onUpdated?: () => Promise<void> | void;
  versionKey?: number;
}) {
  const [guestId, setGuestId] = useState(initialGuestId);
  const [lookup, setLookup] = useState(initialGuestId);
  const [pass, setPass] = useState<GuestPass | null>(null);
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [err, setErr] = useState('');

  const loadPass = useCallback(async (id: string) => {
    setErr('');
    try {
      const data = await api<GuestPass>('/pass/' + encodeURIComponent(id));
      setPass(data);
    } catch (e) {
      setErr((e as Error).message);
      setPass(null);
    }
  }, []);

  useEffect(() => {
    void loadPass(guestId);
  }, [guestId, versionKey, loadPass]);

  async function checkin(needsAssistance: boolean) {
    if (!pass || busy) return;
    setBusy(true);
    setStatusMsg('');
    try {
      const next = await api<GuestPass>('/pass/' + encodeURIComponent(pass.guest_id) + '/checkin', {
        checked_in: true,
        needs_assistance: needsAssistance,
        note: needsAssistance
          ? 'Guest tapped Need Assistance on mobile pass'
          : 'Guest tapped I have landed on mobile pass',
      });
      setPass(next);
      setStatusMsg(
        needsAssistance
          ? 'Hospitality team & organiser alerted for wheelchair/arrival assistance!'
          : 'Checked in! Organiser dashboard updated.',
      );
      if (onUpdated) await onUpdated();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div className="split">
        <div className="winter-bar">
          {[
            ['G001', 'G001 · Dadi Maa (Wheelchair)'],
            ['G002', 'G002 · R. Singhania (VIP)'],
            ['G003', 'G003 · Dr. Meenakshi (Elderly)'],
          ].map(([id, label]) => (
            <button
              key={id}
              type="button"
              className={'trigger-btn'}
              aria-pressed={guestId === id}
              onClick={() => {
                setLookup(id);
                setGuestId(id);
                setStatusMsg('');
              }}
            >
              <QrCode />
              {label}
            </button>
          ))}
        </div>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (lookup.trim()) {
              setGuestId(lookup.trim().toUpperCase());
              setStatusMsg('');
            }
          }}
        >
          <input
            aria-label="Guest ID"
            value={lookup}
            onChange={(e) => setLookup(e.target.value)}
            placeholder="e.g. G001 or VIP01"
            style={{ width: 140 }}
          />
          <button className="btn compact" type="submit">
            Load pass
          </button>
        </form>
      </div>

      {err && <p className="error">{err}</p>}

      {pass && (
        <div className="pass-shell">
          <div className="pass-card stack-small">
            <div className="split">
              <div>
                <span className="overline">Live Mobile QR Pass · v{pass.version}</span>
                <h2 className="mt-1">{pass.name}</h2>
                <p className="muted">
                  {pass.guest_id} · {pass.family_group}
                </p>
              </div>
              <QrBadge value={pass.qr_payload} />
            </div>

            <div className="flex flex-wrap gap-2">
              <span
                className={
                  'warm-badge ' + (pass.zone_kind === 'INDOOR_HEATED' ? 'indoor' : 'outdoor')
                }
              >
                {pass.zone_kind === 'INDOOR_HEATED' ? <Flame size={14} /> : <Snowflake size={14} />}
                {pass.zone_kind === 'INDOOR_HEATED'
                  ? `Indoor Heated (${pass.heaters} heaters)`
                  : 'Outdoor Exposed'}
              </span>
              {pass.vip && <span className="badge resolved">VIP</span>}
              {(pass.elderly || pass.wheelchair) && (
                <span className="badge ok">
                  <Accessibility size={13} />
                  {pass.wheelchair ? 'Wheelchair · Near Exit' : 'Elderly Priority'}
                </span>
              )}
              {pass.checked_in && <span className="badge ok">Landed / Checked In</span>}
              {pass.needs_assistance && <span className="badge warning">Assistance Alert Active</span>}
            </div>

            {pass.alert_reason && (
              <div className="warning-box">
                <b>Latest Update:</b> {pass.alert_reason}
              </div>
            )}

            <div className="metrics">
              <div>
                <span>Assigned Zone</span>
                <b>{pass.zone_id}</b>
              </div>
              <div>
                <span>Table</span>
                <b>{pass.table_id}</b>
              </div>
              <div>
                <span>Shuttle ({pass.shuttle_wave})</span>
                <b>
                  {pass.shuttle_time} IST
                  {pass.fog_buffer_min > 0 ? ` (+${pass.fog_buffer_min}m fog)` : ''}
                </b>
              </div>
              <div>
                <span>Arrival Leg</span>
                <b>{pass.arrival_leg}</b>
              </div>
            </div>

            <div>
              <span className="overline">Revised Ceremony Schedule</span>
              <div className="row-list mt-2">
                {pass.ceremony_schedule.slice(0, 5).map((item) => (
                  <div key={item.id} style={{ padding: '8px 0' }}>
                    <b className="grow">{item.title}</b>
                    <span>{item.start_time} IST</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="flex gap-2 flex-wrap pt-2">
              <button
                type="button"
                className="btn primary grow"
                disabled={busy}
                onClick={() => checkin(false)}
              >
                <PlaneLanding />
                I’ve Landed
              </button>
              <button
                type="button"
                className="btn grow"
                disabled={busy}
                onClick={() => checkin(true)}
              >
                <HandHelping />
                Need Assistance
              </button>
            </div>

            {statusMsg && (
              <p className="callout" role="status">
                {statusMsg}
              </p>
            )}
            <p className="muted" style={{ fontSize: 11 }}>
              QR Payload: <code>{pass.qr_payload}</code>
            </p>
          </div>
        </div>
      )}
    </div>
  );
}

function History({ history }: { history: Stakeholder['history'] }) {
  return (
    <div className="stack-small">
      <h3>Response history</h3>
      {history.length === 0 && <p className="muted">No responses yet.</p>}
      {history
        .slice()
        .reverse()
        .map((h, index) => (
          <div className="log" key={index}>
            <div className="split">
              <Badge status={h.status} />
              <span className="muted">
                v{h.version} · {stamp(h.createdAt)}
              </span>
            </div>
            {h.note && <p>{h.note}</p>}
          </div>
        ))}
    </div>
  );
}

export function Stakeholders(actions: Actions) {
  const { state, run, reload, busy, setState } = actions;
  const [tab, setTab] = useState<'team' | 'pass'>('team');
  const [adding, add] = useState(false);
  const [selected, pick] = useState('');
  const [links, setLinks] = useState<Record<string, string>>({});
  const [confirm, ask] = useState<'revoke' | 'replace' | ''>('');
  const [copied, setCopied] = useState(false);
  const person = state.stakeholders.find((p) => p.id === selected);
  const link = links[selected];
  const close = () => {
    pick('');
    ask('');
    setCopied(false);
  };
  const issue = (revoke: boolean) =>
    run(async () => {
      const result = await api<{ token: string; expiresAt: string }>(
        '/links/' + selected,
        undefined,
        revoke ? 'DELETE' : 'POST',
      );
      setLinks({ ...links, [selected]: revoke ? '' : location.origin + '/#portal/' + result.token });
      ask('');
      setCopied(false);
      await reload();
    });
  return (
    <>
      <Active {...actions} />
      <div className="split">
        <div className="tabs">
          <button type="button" aria-pressed={tab === 'team'} onClick={() => setTab('team')}>
            Event team
          </button>
          <button type="button" aria-pressed={tab === 'pass'} onClick={() => setTab('pass')}>
            Live Guest QR Pass
          </button>
        </div>
        {tab === 'pass' && (
          <a className="text-btn" href="/pass?guestId=G001" target="_blank" rel="noreferrer">
            Open standalone mobile pass <ArrowUpRight />
          </a>
        )}
      </div>

      {tab === 'pass' ? (
        <section className="card section">
          <GuestPassCard guestId="G001" onUpdated={reload} versionKey={state.version} />
        </section>
      ) : (
        <>
          <section className="card">
            <div className="panel-title">
              <div>
                <h2>Event team</h2>
                <p className="muted mt-1">
                  {state.stakeholders.filter((p) => p.status === 'accepted').length} of{' '}
                  {state.stakeholders.length} confirmed · Version {state.version}
                </p>
              </div>
              <div className="actions">
                <button
                  className="btn compact"
                  aria-label="Refresh"
                  disabled={busy}
                  onClick={() => run(reload)}
                >
                  <RefreshCw />
                  <span className="hidden sm:inline">Refresh</span>
                </button>
                <button className="btn compact primary" onClick={() => add(true)}>
                  <UserPlus />
                  Add member
                </button>
              </div>
            </div>
            <div className="row-list people">
              {state.stakeholders.map((p) => (
                <button key={p.id} onClick={() => pick(p.id)}>
                  <Avatar name={p.name} />
                  <div>
                    <b>{p.name}</b>
                    <p className="muted">{p.role}</p>
                  </div>
                  <div className="grow person-detail">
                    {state.event.nodes.find((n) => n.id === p.nodeId)?.detail}
                  </div>
                  <Badge status={p.status} />
                  <span className="text-btn">
                    <Link2 />
                    {p.expiresAt ? 'Manage link' : 'Create link'}
                  </span>
                </button>
              ))}
            </div>
          </section>
          <div className="callout flex gap-3">
            <ShieldCheck />{' '}
            <p>
              Each link shows only that team member’s assignment and history. It updates after approval and
              expires eight hours after the start of the event.
              {!isCloud
                ? ' Local demo links are for testing here. Use the authenticated AWS deployment for external sharing.'
                : ''}
            </p>
          </div>
        </>
      )}

      {adding && (
        <Modal title="Add a team member" close={() => add(false)}>
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              const form = new FormData(e.currentTarget);
              run(async () => {
                const next = await api<State>('/stakeholders', {
                  name: form.get('name'),
                  nodeId: form.get('node'),
                  revision: state.revision,
                });
                const created = next.stakeholders.find(
                  (s) => !state.stakeholders.some((p) => p.id === s.id),
                );
                setState(next);
                add(false);
                if (created) pick(created.id);
              });
            }}
          >
            <label className="field">
              Name
              <input required name="name" maxLength={120} autoComplete="off" />
            </label>
            <label className="field">
              Assigned arrangement
              <select name="node">
                {state.event.nodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.label}
                  </option>
                ))}
              </select>
            </label>
            <p className="muted">
              You can create their private link on the next screen. Only the instructions for the
              selected arrangement will be shared.
            </p>
            <div className="actions">
              <button className="btn" type="button" onClick={() => add(false)}>
                Cancel
              </button>
              <button className="btn primary" disabled={busy}>
                Add to team
              </button>
            </div>
          </form>
        </Modal>
      )}
      {person && (
        <Modal title={person.name + ' · ' + person.role} close={close}>
          <div className="split">
            <h3>Assignment · v{state.version}</h3>
            <Badge status={person.status} />
          </div>
          <p>{state.event.nodes.find((n) => n.id === person.nodeId)?.detail}</p>
          {confirm ? (
            <div className="warning-box stack">
              <p>
                {confirm === 'replace' ? 'Create a replacement link?' : 'Revoke access?'} The existing
                link will stop working immediately.
              </p>
              <div className="actions">
                <button className="btn compact" onClick={() => ask('')}>
                  Cancel
                </button>
                <button
                  className="btn compact danger"
                  disabled={busy}
                  onClick={() => issue(confirm === 'revoke')}
                >
                  Confirm {confirm === 'revoke' ? 'revocation' : 'replacement'}
                </button>
              </div>
            </div>
          ) : person.expiresAt ? (
            <div className="callout stack">
              <b>Link active until {stamp(person.expiresAt)}</b>
              {link ? (
                <>
                  <input
                    aria-label="Stakeholder URL"
                    readOnly
                    value={link}
                    onFocus={(e) => e.target.select()}
                  />
                  <div className="split">
                    <button
                      className="btn compact"
                      onClick={() =>
                        run(async () => {
                          await navigator.clipboard.writeText(link);
                          setCopied(true);
                        })
                      }
                    >
                      {copied ? <Check /> : <Copy />}
                      {copied ? 'Copied' : 'Copy link'}
                    </button>
                    <a className="btn compact primary" href={link} target="_blank" rel="noreferrer">
                      Open portal
                      <ArrowUpRight />
                    </a>
                  </div>
                </>
              ) : (
                <p>The original URL is hidden after a page reload. Replace it if you need a new copy.</p>
              )}
              <div className="split">
                <button className="text-btn" onClick={() => ask('replace')}>
                  <RefreshCw />
                  Replace link
                </button>
                <button className="text-btn red" onClick={() => ask('revoke')}>
                  <Link2Off />
                  Revoke link
                </button>
              </div>
            </div>
          ) : (
            <button className="btn primary" disabled={busy} onClick={() => issue(false)}>
              <Link2 />
              Create private link
            </button>
          )}
          <History history={person.history} />
        </Modal>
      )}
    </>
  );
}

export function PortalPage({ token }: { token: string }) {
  const [data, setData] = useState<Portal>();
  const [note, setNote] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const path = '/portal/' + encodeURIComponent(token);
  useEffect(() => {
    if (busy) return;
    let live = true;
    const refresh = () =>
      api<Portal>(path)
        .then((v) => {
          if (live) {
            setError('');
            setData(v);
          }
        })
        .catch((err) => {
          if (live) {
            setError(err.message);
            setData(undefined);
          }
        });
    refresh();
    const id = setInterval(refresh, 15000);
    return () => {
      live = false;
      clearInterval(id);
    };
  }, [path, retry, busy]);
  async function respond(status: ResponseStatus) {
    if (!data) return;
    if (status !== 'accepted' && !note.trim()) {
      setMessage('Please describe the issue or the help you need.');
      return;
    }
    setBusy(true);
    setMessage('');
    try {
      const next = await api<Portal>(path, { status, note, version: data.version });
      setData(next);
      setNote('');
      setMessage('Response saved. Your organiser can see it now.');
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="portal stack">
      <div className="split">
        <Brand />
        <span className="overline">Stakeholder portal</span>
      </div>
      {!data ? (
        <section className="card section stack">
          <p>{error || 'Loading assignment…'}</p>
          {error && (
            <button className="btn" onClick={() => setRetry(retry + 1)}>
              Retry
            </button>
          )}
        </section>
      ) : (
        <>
          <section className="card section stack">
            <div>
              <h1>{data.eventName}</h1>
              <p className="muted">
                {prettyDate(data.date)} · {clock(data.time)} IST · {data.venue}
              </p>
            </div>
            <div className="split">
              <h3>
                {data.name} · {data.role}
              </h3>
              <Badge status={data.status} />
            </div>
            {data.previous && data.previous !== data.current && (
              <div>
                <span className="overline">Previously</span>
                <p className="muted">{data.previous}</p>
              </div>
            )}
            <div className="callout">
              <span className="overline">Current assignment · v{data.version}</span>
              <p>{data.current}</p>
            </div>
            <label className="field">
              Note to organiser
              <textarea
                maxLength={500}
                value={note}
                placeholder="Required for issues and requests"
                onChange={(e) => setNote(e.target.value)}
              />
            </label>
            <div className="flex gap-2 flex-wrap">
              {(['accepted', 'issue', 'assistance'] as const).map((s, i) => {
                const Icon = [Check, TriangleAlert, HandHelping][i];
                return (
                  <button
                    key={s}
                    className={'btn ' + (!i ? 'primary' : '')}
                    disabled={busy}
                    onClick={() => respond(s)}
                  >
                    <Icon />
                    {['Accept', 'Report issue', 'Request assistance'][i]}
                  </button>
                );
              })}
            </div>
            {message && (
              <p className="callout" role="status">
                {message}
              </p>
            )}
          </section>
          <section className="card section">
            <History history={data.history} />
          </section>
          <p className="muted">This private link is valid until {stamp(data.expiresAt)}.</p>
        </>
      )}
    </main>
  );
}
