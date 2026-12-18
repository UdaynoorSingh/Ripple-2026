import { useCallback, useEffect, useRef, useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import jsQR from 'jsqr';
import { Accessibility, ArrowUpRight, Check, Copy, Flame, HandHelping, PlaneLanding, QrCode, RefreshCw, Snowflake } from 'lucide-react';
import { api } from '../lib/api';
import { isCloud } from '../lib/auth';
import { extractGuestIdFromQr } from '../lib/operations';
import type { GuestPass, State } from '../lib/types';
import { Modal } from './Shared';

type PassLink = { pass: GuestPass; token: string };
function passPath(id: string) {
  return '/pass/' + encodeURIComponent(id);
}

export function GuestDirectory({ state, reload, initialGuest }: {
  state: State; reload: () => Promise<void>; initialGuest?: string;
}) {
  const guests = state.event.guests_manifest || [];
  const requests = guests.filter(g => g.needs_assistance);
  const [guestId, setId] = useState(initialGuest || requests[0]?.id || guests[0]?.id || 'G001');
  const [query, search] = useState('');
  const [err, fail] = useState('');
  const [scanNote, setScanNote] = useState('');
  const qrInput = useRef<HTMLInputElement>(null);
  const pick = (id: string) => { setId(id); search(''); fail(''); };

  async function scanQrFile(file: File) {
    fail('');
    setScanNote('');
    const bitmapUrl = URL.createObjectURL(file);
    try {
      const img = await new Promise<HTMLImageElement>((resolve, reject) => {
        const el = new Image();
        el.onload = () => resolve(el);
        el.onerror = () => reject(new Error('Could not read the QR image.'));
        el.src = bitmapUrl;
      });
      const canvas = document.createElement('canvas');
      canvas.width = img.naturalWidth || img.width;
      canvas.height = img.naturalHeight || img.height;
      const ctx = canvas.getContext('2d');
      if (!ctx) throw new Error('Canvas unavailable in this browser.');
      ctx.drawImage(img, 0, 0);
      const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
      const decoded = jsQR(imageData.data, canvas.width, canvas.height);
      const foundId = decoded ? extractGuestIdFromQr(decoded.data) : null;
      const match = foundId ? guests.find(g => g.id.toLowerCase() === foundId.toLowerCase()) : undefined;
      if (!match) {
        fail(decoded ? `QR decoded (${decoded.data}), but no matching guest pass was found.` : 'No valid Ripple QR code found in that image.');
        return;
      }
      pick(match.id);
      setScanNote(`Scanned QR pass for ${match.name} (${match.id})`);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      URL.revokeObjectURL(bitmapUrl);
    }
  }

  return (
    <div className="stack">
      <form className="guest-search" onSubmit={e => {
        e.preventDefault();
        const lookup = query.trim().toLowerCase();
        const exactId = guests.find(g => g.id.toLowerCase() === lookup);
        const named = guests.filter(g => g.name.toLowerCase() === lookup);
        if (!exactId && named.length > 1) return fail('Several guests have that name. Choose the correct guest ID.');
        const found = exactId || named[0];
        if (found) pick(found.id);
        else fail('Choose a guest from the list or enter their exact ID.');
      }}>
        <input list="guest-names" aria-label="Guest name or ID" placeholder="Guest name or ID"
          required value={query} onChange={e => search(e.target.value)} />
        <datalist id="guest-names">
          {guests.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}
        </datalist>
        <button className="btn" type="submit">Load pass</button>
        <input ref={qrInput} type="file" accept="image/*" capture="environment" className="sr-only"
          aria-label="Upload or capture guest QR code"
          onChange={e => {
            const file = e.target.files?.[0];
            e.target.value = '';
            if (file) void scanQrFile(file);
          }} />
        <button className="btn" type="button" onClick={() => qrInput.current?.click()}>
          <QrCode /> Scan Guest QR
        </button>
      </form>
      {scanNote && <p className="callout" role="status">{scanNote}</p>}
      {err && <p className="error" role="alert">{err}</p>}
      <div className="winter-bar">
        {guests.slice(0, 3).map(g => (
          <button key={g.id} className="trigger-btn" aria-pressed={guestId === g.id}
            onClick={() => pick(g.id)}>{g.id} · {g.name}</button>
        ))}
      </div>
      {requests.length > 0 && <div className="warning-box stack-small">
        <b>Assistance requested</b>
        {requests.map(g => <button key={g.id} onClick={() => pick(g.id)} className="text-btn">
          {g.name} · {g.id} · {g.zone_id} / {g.table_id}</button>)}
      </div>}
      <GuestPassCard key={guestId} guestId={guestId} version={state.revision} onUpdated={reload} />
    </div>
  );
}

export function GuestPassCard({ guestId, token, version, onUpdated }: {
  guestId: string;
  token?: string;
  version?: number;
  onUpdated?: () => Promise<void>;
}) {
  const organiser = token === undefined;
  const [link, setLink] = useState<PassLink>();
  const [message, say] = useState('');
  const [error, fail] = useState('');
  const [busy, working] = useState(false);
  const [rotate, ask] = useState(false);
  const generation = useRef(0);
  const loading = useRef(false);
  const load = useCallback(async (signal?: AbortSignal) => {
    const requestId = ++generation.current;
    try {
      const next = token === undefined
        ? await api<PassLink>('/guest-links/' + encodeURIComponent(guestId), {}, 'POST')
        : { pass: await api<GuestPass>(passPath(guestId), undefined, 'GET', token), token };
      if (!signal?.aborted && generation.current === requestId) { setLink(next); fail(''); }
    } catch (e) {
      if (!signal?.aborted && generation.current === requestId) { setLink(undefined); fail((e as Error).message); }
    }
  }, [guestId, token]);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    const refresh = () => { if (!document.hidden && !loading.current) void load(controller.signal); };
    const timer = organiser ? undefined : setInterval(refresh, 15000);
    if (!organiser) window.addEventListener('focus', refresh);
    return () => {
      controller.abort();
      if (timer) clearInterval(timer);
      window.removeEventListener('focus', refresh);
    };
  }, [load, version, organiser]);

  const pass = link?.pass;
  const url = link ? location.origin + '/pass?guestId=' + encodeURIComponent(link.pass.guest_id) +
    (link.token ? '#pass=' + encodeURIComponent(link.token) : '') : '';

  async function save(action: 'arrive' | 'help' | 'resolve' | 'rotate') {
    if (!link || loading.current) return;
    loading.current = true;
    generation.current++;
    working(true);
    fail('');
    say('');
    try {
      if (action === 'rotate') {
        const next = await api<PassLink>('/guest-links/' + encodeURIComponent(guestId), undefined, 'DELETE');
        setLink(next);
        ask(false);
        say('The old link has been revoked. Share the new pass with this guest.');
      } else {
        const change = action === 'arrive' ? { checked_in: true } : { needs_assistance: action === 'help' };
        const next = await api<GuestPass>(passPath(guestId) + '/checkin', change, 'POST', link.token);
        setLink({ ...link, pass: next });
        say(action === 'help' ? 'Assistance requested. The organiser can see your request.' :
            action === 'resolve' ? 'Assistance request resolved.' : 'You’re checked in.');
      }
      if (onUpdated) await onUpdated();
    } catch (e) {
      ask(false);
      fail((e as Error).message);
    } finally {
      working(false);
      loading.current = false;
    }
  }

  if (!pass) return error ? <div className="stack-small"><p role="alert" className="error">{error}</p>
    <button className="btn" onClick={() => load()}>Try again</button></div> : <p role="status">Opening pass…</p>;
  const indoor = pass.zone_kind === 'INDOOR_HEATED';
  return (
    <div className="pass-shell stack-small">
      <section className="pass-card stack">
        <div className="pass-identity">
          <div>
            <div className="overline">{pass.guest_id} · Version {pass.version}</div>
            <h2>{pass.name}</h2>
            <p className="muted">{pass.event_name}</p>
          </div>
          <QRCodeSVG value={url} title="Open this guest’s live pass" fgColor="#123731" size={152} marginSize={4} level="M" />
        </div>
        <div className="flex flex-wrap gap-2">
          <span className={'warm-badge ' + (indoor ? 'indoor' : 'outdoor')}>
            {indoor ? <Flame size={14} /> : <Snowflake size={14} />}
            {indoor ? 'Indoor heated' : 'Outdoor seating'}
          </span>
          {pass.vip && <span className="badge resolved">VIP</span>}
          {pass.wheelchair && <span className="badge ok"><Accessibility size={14} />Wheelchair access requested</span>}
          {pass.near_exit && <span className="badge ok">Near exit</span>}
          {pass.checked_in && <span className="badge ok">Checked in</span>}
          {pass.needs_assistance && <span className="badge warning">Assistance requested</span>}
        </div>
        <div className="metrics">
          <div><span>Zone</span><b>{pass.zone_id}</b></div>
          <div><span>Table</span><b>{pass.table_id}</b></div>
          <div><span>{pass.shuttle_wave}</span><b>{pass.shuttle_wave === 'Palace-Stay' ? 'On site' : pass.shuttle_time + ' IST'}</b>
            {pass.fog_buffer_min > 0 && <small>+{pass.fog_buffer_min} min fog buffer</small>}</div>
          <div><span>Arrival</span><b>{pass.arrival_leg}</b></div>
        </div>
        {pass.alert_reason && <p className="warning-box">{pass.alert_reason}</p>}
        {organiser && <div className="stack-small">
          <div className="actions">
            <a className="btn primary" href={url} target="_blank" rel="noreferrer">Open guest pass <ArrowUpRight /></a>
            <button className="btn" onClick={async () => {
              try { await navigator.clipboard.writeText(url); say('Pass link copied.'); }
              catch { fail('Copying failed. Open the pass and copy its address instead.'); }
            }}><Copy />Copy link</button>
          </div>
          {isCloud ? <button className="text-btn" disabled={busy} onClick={() => ask(true)}>Revoke and replace link</button>
            : <p className="muted">Local demo · This link opens on this computer. A phone needs a reachable deployment.</p>}
        </div>}
        <div className="actions">
          <button className="btn primary grow" disabled={busy || pass.checked_in} onClick={() => save('arrive')}>
            {pass.checked_in ? <Check /> : <PlaneLanding />}{pass.checked_in ? 'Checked in' : 'Check in'}</button>
          <button className="btn grow" disabled={busy} onClick={() => save(pass.needs_assistance ? 'resolve' : 'help')}>
            <HandHelping />{pass.needs_assistance ? 'Resolve assistance' : 'Need Assistance'}</button>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        {message && <p className="callout" role="status">{message}</p>}
        <div>
          <div className="split"><h3>Schedule · IST</h3><button className="icon-btn" aria-label="Refresh pass"
            disabled={busy} onClick={() => load()}><RefreshCw /></button></div>
          <div className="row-list">{pass.ceremony_schedule.map(item => <div key={item.id}>
            <span className="grow">{item.title}</span><b>{item.start_time}{item.day_offset ? ' +' + item.day_offset + 'd' : ''}</b></div>)}</div>
        </div>
      </section>
      {rotate && <Modal title="Replace this pass?" close={() => ask(false)}>
        <p>The old QR code and link will stop working for {pass.name}.</p>
        <button className="btn danger" disabled={busy} onClick={() => save('rotate')}>Revoke and replace</button>
      </Modal>}
    </div>
  );
}
