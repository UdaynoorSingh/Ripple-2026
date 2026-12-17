import {
  ArrowRight,
  ArrowUpRight,
  CalendarDays,
  MapPin,
  Users,
  FlaskConical,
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
import type { Actions, EventHealth, HealthPill } from '../lib/types';
import Graph from './Graph';
import { Avatar } from './Shared';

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

export function HealthStrip({ state, go }: Actions) {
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
    [health.guest_arrivals, () => go('Stakeholders'), <TrainFront size={18} key="t" />],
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
          <span className="pill-dot" />
          <span className="tile">{icon}</span>
          <div>
            <b>{pill.label}</b>
            <small>{pill.detail}</small>
          </div>
          <span className="pill-tag">{pill.status}</span>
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
              {w.rain}% precip · {w.stale ? 'Stale snapshot' : 'Fresh'}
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
        <b>{disruptionName[a.disruption.type]}</b> · {a.affected.length} arrangements affected ·{' '}
        {a.agent?.source === 'strands-bedrock' ? 'Strands + Bedrock' : 'Strands + Deterministic Solver'}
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
  const pending = stakeholders.filter((s) => s.status !== 'accepted').length;
  const hasAlert = Boolean(
    analysis ||
    stakeholders.some((p) => ['issue', 'assistance'].includes(p.status)) ||
    event.capacity < event.guests,
  );
  return (
    <>
      <HealthStrip {...props} />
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
            {hasAlert ? 'Disruption triage active' : 'All constraints green'}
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
              {event.guests.toLocaleString('en-IN')} guests ({event.indoorCapacity} indoor heated)
            </span>
          </div>
        </div>
      </section>
      <Active {...props} />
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
              <button className="text-btn" onClick={() => go('Stakeholders')}>
                View all & QR Pass <ArrowUpRight />
              </button>
            </div>
            <div className="progress-text">
              <span>
                {stakeholders.length - pending} of {stakeholders.length} confirmed
              </span>
              <span>{pending} pending</span>
            </div>
            <div className="track">
              <div style={{ width: 100 - (pending / stakeholders.length) * 100 + '%' }} />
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
