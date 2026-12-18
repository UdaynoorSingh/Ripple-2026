import { useState, useEffect } from 'react';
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
} from 'lucide-react';
import { Avatar, Brand, Badge, Modal } from './Shared';
import { stamp, clock, prettyDate, api } from '../lib/api';
import { isCloud } from '../lib/auth';
import type { Actions, Portal, Stakeholder, ResponseStatus, State } from '../lib/types';
import { Active } from './Overview';

import { GuestDirectory } from './GuestPass';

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

export function Stakeholders(actions: Actions & { pass: boolean | string; onPassChange: (open: boolean) => void }) {
  const { state, run, reload, busy, setState } = actions;
  const tab = actions.pass ? 'pass' : 'team';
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
          <button type="button" aria-pressed={tab === 'team'} onClick={() => actions.onPassChange(false)}>
            Event team
          </button>
          <button type="button" aria-pressed={tab === 'pass'} onClick={() => { if (!actions.pass) actions.onPassChange(true); }}>
            Live Guest QR Pass
          </button>
        </div>
      </div>

      {tab === 'pass' ? (
        <section className="card section">
          <GuestDirectory state={state} reload={reload}
            initialGuest={typeof actions.pass === 'string' ? actions.pass : undefined} />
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
