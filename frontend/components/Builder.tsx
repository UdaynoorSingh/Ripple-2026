import { useState } from 'react';
import { Save, Paperclip, Download, Trash2, Plus } from 'lucide-react';
import { Tile, nodeIcons } from './Shared';
import { api, request } from '../lib/api';
import type { Actions, State, EventPlan, Arrangement } from '../lib/types';

const fields = [
  ['name', 'Event name', 'text'],
  ['venue', 'Venue', 'text'],
  ['city', 'City in India', 'text'],
  ['date', 'Event date', 'date'],
  ['time', 'Start time (IST)', 'time'],
  ['guests', 'Guests', 'number'],
  ['budget', 'Remaining recovery budget (₹)', 'number'],
  ['minutes', 'Recovery window (min)', 'number'],
  ['capacity', 'Venue capacity', 'number'],
  ['indoorCapacity', 'Indoor seats', 'number'],
] as const;
const resources = ['Tents', 'Annex', 'Generator', 'Shuttles', 'Extra seating', 'Backup crew'];
export default function Builder({ state, go, setState, notify, busy, run }: Actions) {
  const [event, change] = useState<EventPlan>(state.event);
  const [editing, setEditing] = useState('venue');
  const [tab, setTab] = useState(0);
  const [initialVersion] = useState(state.version);
  const stale = state.version !== initialVersion;
  const current = event.nodes.find((n) => n.id === editing)!;
  const update = (patch: Partial<EventPlan>) => change((prev) => ({ ...prev, ...patch }));
  const toggle = (key: 'resources' | 'unavailable', id: string) =>
    update({
      [key]: event[key].includes(id) ? event[key].filter((s) => s !== id) : [...event[key], id],
    });
  const patchNode = (patch: Partial<Arrangement>) =>
    update({ nodes: event.nodes.map((n) => (n.id === editing ? { ...n, ...patch } : n)) });
  const add = () => {
    const id = 'node-' + Date.now();
    update({
      nodes: [...event.nodes, { id, label: 'New arrangement', detail: '', status: 'ok' }],
      edges: [...event.edges, ['venue', id]],
    });
    setEditing(id);
  };
  const remove = () => {
    update({
      nodes: event.nodes.filter((n) => n.id !== editing),
      edges: event.edges.filter((e) => !e.includes(editing)),
      unavailable: event.unavailable.filter((id) => id !== editing),
    });
    setEditing('venue');
  };
  const save = () =>
    run(async () => {
      if (event.nodes.some((n) => !n.label.trim())) throw new Error('Every arrangement needs a name.');
      if (event.guests < 1 || event.capacity < 1)
        throw new Error('Enter at least one guest and a positive capacity.');
      const next = await api<State>('/event', { event, revision: state.revision });
      setState(next);
      notify('Event saved as version ' + next.version);
      go('Overview');
    });
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      <div className="split">
        <div className="tabs">
          {['Event details', 'Arrangements', 'Documents'].map((name, i) => (
            <button key={name} type="button" aria-pressed={tab === i} onClick={() => setTab(i)}>
              {name}
            </button>
          ))}
        </div>
        <button className="btn primary" type="submit" disabled={busy || stale}>
          <Save />
          Save event
        </button>
      </div>
      {stale && <p className="warning-box">A newer version was saved. Reopen the builder to edit it.</p>}
      {state.analysis && (
        <p className="warning-box">
          Saving a new event version will clear the current disruption. Run the report again to check
          your updated plan.
        </p>
      )}
      {tab === 0 && (
        <>
          <section className="card section stack">
            <h2>Event details</h2>
            <div className="fields">
              {fields.map(([key, label, type]) => (
                <label className="field" key={key}>
                  {label}
                  <input
                    required
                    type={type}
                    min={type === 'number' ? 0 : undefined}
                    maxLength={120}
                    value={event[key]}
                    onChange={(e) =>
                      update({ [key]: type === 'number' ? Number(e.target.value) : e.target.value })
                    }
                  />
                </label>
              ))}
            </div>
            <label className="check">
              <input
                type="checkbox"
                checked={event.accessible}
                onChange={() => update({ accessible: !event.accessible })}
              />
              Step-free access available
            </label>
            {event.capacity < event.guests && (
              <p className="warning-box">
                Venue capacity is short by {event.guests - event.capacity} seats.
              </p>
            )}
          </section>
          <section className="card section stack">
            <h2>Available resources</h2>
            <div className="fields">
              {resources.map((r) => (
                <label className="check" key={r}>
                  <input
                    type="checkbox"
                    checked={event.resources.includes(r)}
                    onChange={() => toggle('resources', r)}
                  />
                  {r}
                </label>
              ))}
            </div>
            <h3>Available teams</h3>
            <div className="fields">
              {state.stakeholders
                .filter(
                  (p, i, list) =>
                    list.findIndex((other) => other.nodeId === p.nodeId) === i &&
                    event.nodes.some((n) => n.id === p.nodeId),
                )
                .map((p) => (
                  <label className="check" key={p.id}>
                    <input
                      type="checkbox"
                      checked={!event.unavailable.includes(p.nodeId)}
                      onChange={() => toggle('unavailable', p.nodeId)}
                    />
                    {p.role}
                  </label>
                ))}
            </div>
          </section>
        </>
      )}
      {tab === 1 && (
        <div className="builder-cols">
          <section className="card">
            <div className="panel-title">
              <h2>Arrangements</h2>
              <button
                className="btn compact"
                disabled={event.nodes.length >= 32}
                type="button"
                onClick={add}
              >
                <Plus />
                Add
              </button>
            </div>
            <div className="row-list build-list">
              {event.nodes.map((n) => (
                <button
                  type="button"
                  key={n.id}
                  onClick={() => setEditing(n.id)}
                  aria-pressed={editing === n.id}
                >
                  <Tile id={n.id} />
                  <b>{n.label}</b>
                </button>
              ))}
            </div>
          </section>
          <section className="card section stack self-start">
            <div className="split">
              <h2>Edit arrangement</h2>
              {!Object.hasOwn(nodeIcons, editing) && (
                <button className="text-btn red" type="button" onClick={remove}>
                  <Trash2 />
                  Remove
                </button>
              )}
            </div>
            {!Object.hasOwn(nodeIcons, editing) &&
              state.stakeholders.some((s) => s.nodeId === editing) && (
                <p className="warning-box">
                  Removing this arrangement and saving the event will archive its team members and revoke
                  their links.
                </p>
              )}
            <label className="field">
              Name
              <input
                value={current.label}
                maxLength={120}
                required
                onChange={(e) => patchNode({ label: e.target.value })}
              />
            </label>
            <label className="field">
              Instructions
              <textarea
                rows={3}
                value={current.detail}
                maxLength={500}
                onChange={(e) => patchNode({ detail: e.target.value })}
              />
            </label>
            <div>
              <h3>Depends on</h3>
              <p className="muted">
                When one of the selected arrangements changes, Ripple will flag this arrangement too.
                Dependencies must be free of cycles.
              </p>
            </div>
            <div className="fields small">
              {event.nodes
                .filter((n) => n.id !== editing)
                .map((n) => {
                  const checked = event.edges.some(([from, to]) => from === n.id && to === editing);
                  return (
                    <label key={n.id} className="check">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() =>
                          update({
                            edges: checked
                              ? event.edges.filter(([from, to]) => from !== n.id || to !== editing)
                              : [...event.edges, [n.id, editing]],
                          })
                        }
                      />
                      {n.label}
                    </label>
                  );
                })}
            </div>
          </section>
        </div>
      )}
      {tab === 2 && (
        <section className="card section stack">
          <h2>Event documents</h2>
          <p className="muted">
            Upload venue layouts, vendor quotes or guest lists. Files are saved immediately and are only
            visible to the organiser. PDF, PNG or JPEG up to 3 MiB each.
          </p>
          <label className="field">
            Upload a document
            <input
              type="file"
              disabled={busy}
              accept="application/pdf,image/png,image/jpeg"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = '';
                if (file)
                  run(async () => {
                    if (file.size > 3145728) throw new Error('The file is larger than 3 MiB.');
                    setState(await api<State>('/documents?name=' + encodeURIComponent(file.name), file));
                    notify('Document uploaded');
                  });
              }}
            />
          </label>
          <div className="row-list">
            {state.documents.map((doc) => (
              <button
                key={doc.id}
                type="button"
                onClick={() =>
                  run(async () => {
                    const blob = await (await request('/documents/' + doc.id)).blob();
                    const link = document.createElement('a');
                    link.href = URL.createObjectURL(blob);
                    link.download = doc.name;
                    link.click();
                    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
                  })
                }
              >
                <Paperclip />
                <b className="grow">{doc.name}</b>
                {Math.ceil(doc.size / 1024)} KB
                <Download />
              </button>
            ))}
          </div>
        </section>
      )}
    </form>
  );
}
