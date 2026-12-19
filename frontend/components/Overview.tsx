import { useEffect, useRef, useState } from 'react';
import {
  Mic, MicOff, MessageSquareText, UserPlus, CloudFog,
  ArrowRight,
  ArrowUpRight,
  CalendarDays,
  MapPin,
  Users,
  Pencil,
  RefreshCw,
  Droplets,
  CheckCircle2,
  Clock3,
  CircleAlert,
  CloudRain,
  ShieldCheck,
  CircleDollarSign,
  Timer,
  Waypoints,
  ThermometerSnowflake,
  Flame,
  TrainFront,
  Utensils,
} from 'lucide-react';
import { prettyDate, clock, api, money, disruptionName, labels } from '../lib/api';
import type { Actions, EventHealth, HealthPill, Risk } from '../lib/types';
import Graph from './Graph';
import { ScheduleSummary } from './Schedule';
import { Avatar } from './Shared';

type Recognizer = {
  start: () => void;
  stop: () => void;
  abort: () => void;
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: (event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
  onerror: (event: { error?: string }) => void;
  onend: () => void;
};
type SpeechCtor = new () => Recognizer;
type VoiceWindow = Window & { SpeechRecognition?: SpeechCtor; webkitSpeechRecognition?: SpeechCtor };

function voiceErrorMessage(code?: string) {
  switch (code) {
    case 'not-allowed':
    case 'service-not-allowed':
      return 'Microphone access denied. Allow mic permission in your browser site settings and try again.';
    case 'no-speech':
      return 'No speech detected. Check your microphone and try speaking again.';
    case 'audio-capture':
      return 'No microphone detected. Connect or enable a microphone and try again.';
    case 'network':
      return 'Speech service unreachable. Check your internet connection (Brave blocks browser speech APIs; use Chrome or Edge).';
    case 'language-not-supported':
      return 'Indian English speech pack is unavailable. Retrying with default browser language…';
    default:
      return code
        ? `Voice input unavailable (${code}). Type the incident above.`
        : 'Voice input is unavailable. Type the incident above.';
  }
}

function getSpeechCtor(): SpeechCtor | undefined {
  if (typeof window === 'undefined') return undefined;
  const browser = window as VoiceWindow;
  return browser.SpeechRecognition || browser.webkitSpeechRecognition;
}

function IncidentBar({ triggerWinter, submitIncident, busy, state }: Actions) {
  const [text, setText] = useState('');
  const [listening, listen] = useState(false);
  const [voiceError, setError] = useState('');
  const [voiceReady, setVoiceReady] = useState(false);
  const mic = useRef<Recognizer | null>(null);
  const retriedLang = useRef(false);

  useEffect(() => {
    setVoiceReady(Boolean(getSpeechCtor()));
    return () => {
      mic.current?.abort();
      mic.current = null;
    };
  }, []);

  const startListening = (lang: string) => {
    const Speech = getSpeechCtor();
    if (!Speech) {
      setError('Voice input is not supported in this browser. Use Chrome or Edge, or type the incident above.');
      return;
    }
    try {
      const recognizer = new Speech();
      mic.current = recognizer;
      recognizer.lang = lang;
      recognizer.continuous = false;
      recognizer.interimResults = true;
      recognizer.maxAlternatives = 1;
      recognizer.onresult = (event) => {
        let transcript = '';
        for (let i = 0; i < event.results.length; i++) {
          transcript += event.results[i][0].transcript;
        }
        setText(transcript.trim().slice(0, 500));
        setError('');
      };
      recognizer.onend = () => {
        mic.current = null;
        listen(false);
      };
      recognizer.onerror = (event) => {
        const code = event?.error;
        if (code === 'aborted') {
          listen(false);
          return;
        }
        if (code === 'language-not-supported' && !retriedLang.current) {
          retriedLang.current = true;
          mic.current = null;
          startListening(navigator.language || 'en-US');
          return;
        }
        mic.current = null;
        listen(false);
        setError(voiceErrorMessage(code));
      };
      setError('');
      listen(true);
      recognizer.start();
    } catch {
      mic.current = null;
      listen(false);
      setError('Could not start the microphone. Check browser permissions and try again.');
    }
  };

  const record = () => {
    if (listening) {
      mic.current?.stop();
      return;
    }
    retriedLang.current = false;
    startListening('en-IN');
  };

  return (
    <section className="card incident-bar">
      <div className="incident-label">
        <label htmlFor="incident-text">What changed?</label>
        <span>{state.analysis ? 'Preview only · Report saved' : 'Review before approval'}</span>
      </div>
      <form onSubmit={(e) => { e.preventDefault(); if (text.trim()) submitIncident(text.trim()); }}>
        <div className="incident-input">
          <MessageSquareText size={19} />
          <input id="incident-text" aria-label="Describe an incident" value={text} required maxLength={500}
            placeholder={listening ? 'Listening… speak now' : 'Caterer van stuck 40 min, 15 early guests…'}
            onChange={(e) => setText(e.target.value)} />
          <button type="button" className="icon-btn"
            aria-label={listening ? 'Stop listening' : 'Dictate incident'}
            title={voiceReady ? (listening ? 'Stop listening' : 'Speak incident') : 'Voice input requires Chrome or Edge'}
            aria-pressed={listening} disabled={busy} onClick={record}>
            {listening ? <MicOff /> : <Mic />}
          </button>
        </div>
        <button type="submit" className="btn primary" disabled={busy || !text.trim() || listening}>
          Analyse <ArrowRight />
        </button>
      </form>
      {voiceError && <p className="muted" role="status">{voiceError}</p>}
      <div className="winter-bar">
        <span className="muted">Quick tests</span>
        <button className="trigger-btn" disabled={busy} aria-label="Simulate Fog Delay (Train +115m)"
          onClick={() => triggerWinter({ type: 'fog_delay', amount: 115 })}><CloudFog /> Fog delay +115m</button>
        <button className="trigger-btn" disabled={busy} aria-label="Simulate Cold Wave (Temp → 5°C)"
          onClick={() => triggerWinter({ type: 'cold_wave', amount: 5 })}><ThermometerSnowflake /> Cold wave 5°C</button>
        <button className="trigger-btn" disabled={busy} aria-label="Simulate +25 VIP RSVPs"
          onClick={() => triggerWinter({ type: 'vip_surge', amount: 25 })}><UserPlus /> +25 VIP RSVPs</button>
      </div>
    </section>
  );
}

function RiskPanel({ risk, refresh, busy }: { risk: Risk; refresh: () => void; busy: boolean }) {
  const live = risk.source === 'open-meteo-live';
  const groups = [
    { title: 'Thermal risk', unit: '/100', icon: <ThermometerSnowflake size={17} />,
      rows: Object.entries(risk.zones).map(([label, r]) => ({ label, score: r.thermal_risk_score, ...r })) },
    { title: 'Fog delay', unit: '%', icon: <CloudFog size={17} />,
      rows: Object.entries(risk.arrival_legs).map(([label, r]) => ({
        label, score: 100 * r.fog_delay_probability, low: 100 * r.low, high: 100 * r.high,
      })) },
  ];
  return (
    <section className="card outlook">
      <div className="split">
        <h2>Winter outlook</h2>
        <div className="outlook-source">
          <span className={'badge ' + (live ? 'ok' : 'warning')} title={risk.last_updated || 'No weather snapshot'}>
            {live ? 'Live · Open-Meteo' : risk.is_stale ? 'Stale · Fallback' : 'Offline fallback'}
            {risk.data_age_minutes !== null && ' · ' + risk.data_age_minutes + 'm ago'}
          </span>
          <button aria-label="Update outlook" title="Get live weather" className="icon-btn" onClick={refresh} disabled={busy}>
            <RefreshCw size={16} />
          </button>
        </div>
      </div>
      <div className="risk-grid">
        {groups.map((group) => (
          <div key={group.title}>
            <h3>{group.icon}{group.title} <small>{group.unit}</small></h3>
            {group.rows.map(({ label, score, low, high }) => (
              <div className="risk-line" key={label}>
                <span>{label}</span>
                <div className="risk-track">
                  <i style={{ width: score + '%', background: score >= 70 ? '#bb4a40' : score >= 40 ? '#dc932e' : '#169588' }} />
                </div>
                <b>{Math.round(score)}{group.unit === '%' ? '%' : ''}</b>
                <small>{Math.round(low)}–{Math.round(high)}{group.unit === '%' ? '%' : ''}</small>
              </div>
            ))}
          </div>
        ))}
      </div>
      <p className="muted">Based on {risk.temperature_c}°C · Ranges show 90% model uncertainty.
        {risk.flags.length > 0 && <strong> Watch {risk.flags.map((f) => f.target).join(', ')}.</strong>}
      </p>
    </section>
  );
}

function ForecastArt({ rain }: { rain: boolean }) {
  return (
    <svg className="forecast-art" viewBox="0 0 140 110" aria-hidden="true">
      <defs>
        <linearGradient id="cloud" x1=".2" y1="0" x2=".62" y2="1">
          <stop stopColor="white" />
          <stop offset=".5" stopColor="#f4faff" />
          <stop offset="1" stopColor="#afc9e0" />
        </linearGradient>
        <linearGradient id="sun" x1=".25" y1="0" x2=".55" y2="1">
          <stop stopColor="#ffe69a" />
          <stop offset="1" stopColor="#ffaf36" />
        </linearGradient>
        <linearGradient id="grey" x1=".2" y1="0" x2=".48" y2="1">
          <stop stopColor="#dcebf5" />
          <stop offset="1" stopColor="#88adca" />
        </linearGradient>
        <filter id="shade" x="-30%" y="-40%" width="170%" height="200%">
          <feDropShadow dx="0" dy="5" stdDeviation="5" floodColor="#5b80aa" floodOpacity=".20" />
        </filter>
      </defs>
      {!rain && (
        <g transform="translate(91,34)">
          <circle r="24" fill="url(#sun)" />
          {Array.from({ length: 8 }, (_, i) => (
            <path
              key={i}
              d="M0 -29v-4"
              transform={'rotate(' + i * 45 + ')'}
              stroke="#f4ba4c"
              strokeWidth="3"
              strokeLinecap="round"
            />
          ))}
        </g>
      )}
      <g filter="url(#shade)">
        {rain && (
          <path d="M65 57a15 15 0 1 1 0-30 24 24 0 0 1 46 5 13 13 0 0 1 1 26Z" fill="url(#grey)" />
        )}
        <path
          d="M32 76a18 18 0 0 1-2-36 29 29 0 0 1 55-3 20 20 0 1 1 5 39Z"
          fill="url(#cloud)"
          stroke="#ffffffaa"
        />
      </g>
      {rain && (
        <path
          d="M40 84l-5 9m21-7-7 13m24-15-6 10m21-9-7 13"
          stroke="#5998ca"
          strokeWidth="4"
          strokeLinecap="round"
        />
      )}
    </svg>
  );
}

export function HealthStrip({ state, go, openPass }: Actions) {
  const fallback: EventHealth = {
    seating_heaters: {
      label: 'Seating & Heaters',
      status: state.analysis ? 'Red' : 'Green',
      detail: `${state.event.indoorCapacity} indoor heated seats`,
    },
    guest_arrivals: {
      label: 'Guest Arrivals',
      status: state.analysis ? 'Amber' : 'Green',
      detail: `${state.event.guests} guests · Shatabdi 12013 tracked`,
    },
    catering_shuttles: {
      label: 'Catering & Shuttles',
      status: state.analysis ? 'Amber' : 'Green',
      detail: '12-seat shuttle fleet & 4 winter counters',
    },
  };
  const health = state.health || fallback;
  const items: [HealthPill, () => void, React.ReactNode][] = [
    [health.seating_heaters, () => go('Ripple graph'), <Flame size={18} key="f" />],
    [health.guest_arrivals, openPass, <TrainFront size={18} key="t" />],
    [
      health.catering_shuttles,
      () => go(state.analysis ? 'Recovery plans' : 'Timeline'),
      <Utensils size={18} key="u" />,
    ],
  ];
  return (
    <section className="health-strip" aria-label="Live event health">
      {items.map(([pill, onClick, icon]) => (
        <button key={pill.label} className={'health-pill ' + pill.status} onClick={onClick}>

          <span className="tile">{icon}</span>
          <div>
            <b>{pill.label}</b>
            <small>{pill.detail}</small>
          </div>
          <span className="pill-tag"><i />{pill.status === 'Red' ? 'Critical' : pill.status === 'Amber' ? 'Watch' : 'Ready'}</span>
        </button>
      ))}
    </section>
  );
}

export function WeatherWatch({ state, run, busy, reload, triggerWinter, notify }: Actions) {
  const w = state.weather;
  const refresh = () =>
    run(async () => {
      await api('/weather', {});
      await reload();
      notify('Forecast refreshed from Open-Meteo');
    });
  const rain = (w?.rain ?? 0) >= 50 || /rain/i.test(w?.description || '');
  return (
    <section className="card weather">
      <div className="flex justify-between items-center">
        <h2>Udaipur weather watch</h2>
        <button
          className="icon-btn"
          onClick={refresh}
          title="Refresh live forecast"
          aria-label="Refresh live forecast"
          disabled={busy}
        >
          <RefreshCw size={16} />
        </button>
      </div>
      {w ? (
        <>
          <div className="forecast">
            <ForecastArt rain={rain} />
            <div className="temp">{Math.round(w.temperature)}°C</div>
            <strong>{w.description}</strong>
            <span className="rain">
              <Droplets size={15} />
              {w.rain}% precip · {w.source === 'demo' ? 'Sample' : state.ml_risk?.is_stale ? 'Stale snapshot' : 'Fresh'}
            </span>
          </div>
          <div className="source">
            {w.source === 'demo' ? (
              'Sample winter forecast'
            ) : (
              <>
                <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">
                  Open-Meteo
                </a>{' '}
                · {w.location || state.event.city}
              </>
            )}{' '}
            · {clock(state.event.time)} IST
          </div>
        </>
      ) : (
        <p className="muted my-4">
          Check the forecast for {state.event.city} around {clock(state.event.time)} on{' '}
          {prettyDate(state.event.date)}.
        </p>
      )}
      {w ? (
        <button
          className="btn weather-btn"
          disabled={busy}
          onClick={() =>
            triggerWinter({
              type: 'cold_wave',
              amount: 5,
              note: 'Cold wave dropped Udaipur lawn temp to 5°C (<8°C safety threshold).',
            })
          }
        >
          <ThermometerSnowflake />
          Simulate Cold Wave (5°C)
          <ArrowRight />
        </button>
      ) : (
        <button className="btn" disabled={busy} onClick={refresh}>
          <CloudRain />
          Get live forecast
        </button>
      )}
    </section>
  );
}

export function Active({ state, go }: Actions) {
  const a = state.analysis;
  return a ? (
    <div className="alert-bar">
      <span>
        <CircleAlert />
        <b>{a.incident ? a.disruption.note : disruptionName[a.disruption.type]}</b> · {a.affected.length} arrangements affected
      </span>
      <button className="text-btn" onClick={() => go('Recovery plans')}>
        Review & Approve <ArrowRight />
      </button>
    </div>
  ) : null;
}

export default function Overview(props: Actions) {
  const { go, state, report } = props;
  const { event, analysis, stakeholders } = state;
  const affected = analysis?.event || event;
  const requests = event.guests_manifest?.filter(g => g.needs_assistance).length || 0;
  const pending = stakeholders.filter((s) => s.status !== 'accepted').length;
  const hasAlert = Boolean(
    requests ||
    analysis ||
    stakeholders.some((p) => ['issue', 'assistance'].includes(p.status)) ||
    event.capacity < event.guests,
  );
  return (
    <>
      <section className="hero">
        <div className="hero-art" />
        <button
          className="hero-edit"
          title="Edit event"
          aria-label="Edit event"
          onClick={() => go('Event builder')}
        >
          <Pencil size={15} />
        </button>
        <div className="hero-copy">
          <div className={'badge ' + (hasAlert ? 'warning' : 'ok')}>
            <i className="dot" />
            {hasAlert ? 'Needs attention' : 'Event on track'}
          </div>
          <h1>{event.name}</h1>
          <div className="meta">
            <span>
              <CalendarDays />
              {prettyDate(event.date)}
            </span>
            <span>
              <MapPin />
              {event.venue}, {event.city}
            </span>
            <span>
              <Users />
              {event.guests.toLocaleString('en-IN')} guests · {event.indoorCapacity} heated seats
            </span>
          </div>
        </div>
      </section>
      {requests > 0 && (
        <div className="alert-bar">
          <span><CircleAlert /> {requests} guest assistance {requests === 1 ? 'request' : 'requests'}</span>
          <button className="text-btn" onClick={props.openPass}>View requests <ArrowRight /></button>
        </div>
      )}
      <Active {...props} />
      <div className="overview-tools">
        <IncidentBar {...props} />
        <ScheduleSummary {...props} />
      </div>
      <HealthStrip {...props} />
      {state.ml_risk && <RiskPanel risk={state.ml_risk} busy={props.busy} refresh={() => props.run(async () => {
        await api('/weather', {});
        await props.reload();
        props.notify('Weather updated from Open-Meteo');
      })} />}
      <div className="overview-cols">
        <Graph
          event={affected}
          expand={() => go('Ripple graph')}
          edit={() => go('Event builder')}
          report={(nodeId) => report(false, { type: 'custom', nodeId })}
        />
        <div className="rail">
          <WeatherWatch {...props} />
          <section className="card stakeholder-summary">
            <div className="flex justify-between items-center">
              <h2>Stakeholders</h2>
              <button className="text-btn" onClick={props.openPass}>
                Guest passes <ArrowUpRight />
              </button>
            </div>
            <div className="progress-text">
              <span>
                {stakeholders.length - pending} of {stakeholders.length} confirmed
              </span>
              <span>{pending} pending</span>
            </div>
            <div className="track">
              <div style={{ width: (stakeholders.length ? 100 - (pending / stakeholders.length) * 100 : 0) + '%' }} />
            </div>
            <div className="quick-people">
              {[...stakeholders]
                .sort(
                  (a, b) =>
                    Number(['issue', 'assistance'].includes(b.status)) -
                    Number(['issue', 'assistance'].includes(a.status)),
                )
                .slice(0, 3)
                .map((s) => (
                  <button key={s.id} onClick={() => go('Stakeholders')}>
                    <Avatar name={s.name} />
                    <div>
                      <b>{s.name}</b>
                      <p>{s.role}</p>
                    </div>
                    <span title={labels[s.status]} aria-label={labels[s.status]} className={s.status}>
                      {s.status === 'accepted' ? (
                        <CheckCircle2 />
                      ) : s.status === 'pending' ? (
                        <Clock3 />
                      ) : (
                        <CircleAlert />
                      )}
                    </span>
                  </button>
                ))}
            </div>
          </section>
        </div>
      </div>
      <section className="card stats">
        <button onClick={() => go('Ripple graph')}>
          <Waypoints />
          <div>
            <span>Arrangements</span>
            <b>{event.nodes.length}</b>
          </div>
        </button>
        <button onClick={() => go('Event builder')}>
          <CircleDollarSign />
          <div>
            <span>Recovery reserve</span>
            <b>{money(event.budget)}</b>
          </div>
        </button>
        <button onClick={() => go('Event builder')}>
          <Timer />
          <div>
            <span>Recovery window</span>
            <b>{event.minutes} min</b>
          </div>
        </button>
        <button onClick={() => go('Timeline')}>
          <ShieldCheck />
          <div>
            <span>Current version</span>
            <b>Version {state.version}</b>
          </div>
        </button>
      </section>
    </>
  );
}
