'use client';
import { useEffect, useState, useCallback } from 'react';
import {
  LayoutDashboard,
  Network,
  CalendarCog,
  UsersRound,
  History,
  ShieldCheck,
  FlaskConical,
  TriangleAlert,
  Bell,
  Zap,
  Menu,
  X,
  ArrowRight,
  CloudRain,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  HelpCircle,
  FileArchive,
  CircleCheck,
  ChevronRight,
  LifeBuoy,
  CloudFog,
  ThermometerSnowflake,
  UserPlus,
  type LucideIcon,
} from 'lucide-react';
import type { Page, Actions, State, Disruption, Analysis } from '../lib/types';
import { api, labels, disruptionName } from '../lib/api';
import { signedIn, signOut, isCloud } from '../lib/auth';
import { Brand, Modal } from '../components/Shared';
import Login from '../components/Login';
import Overview, { Active } from '../components/Overview';
import Graph from '../components/Graph';
import { Report, Impact, Planner, StartRecovery } from '../components/Recovery';
import { PortalPage, Stakeholders } from '../components/Stakeholders';
import Timeline from '../components/Timeline';
import Builder from '../components/Builder';

const groups: { name: string; items: [Page, LucideIcon][] }[] = [
  {
    name: 'Workspace',
    items: [
      ['Overview', LayoutDashboard],
      ['Ripple graph', Network],
      ['Event builder', CalendarCog],
      ['Stakeholders', UsersRound],
      ['Timeline', History],
    ],
  },
  {
    name: 'Planning',
    items: [
      ['Disruptions', TriangleAlert],
      ['Recovery plans', ShieldCheck],
      ['Simulation lab', FlaskConical],
    ],
  },
];
const pages = groups.flatMap((g) => g.items.map(([item]) => item));
const slug = (page: Page) => page.toLowerCase().replaceAll(' ', '-');
function Splash() {
  return (
    <main className="splash">
      <Brand />
      <span>Opening workspace…</span>
    </main>
  );
}
export default function Root() {
  const [token, setToken] = useState<string>();
  const [auth, setAuth] = useState(false);
  const [page, show] = useState<Page>('Overview');
  useEffect(() => {
    const read = () => {
      const hash = location.hash.slice(1);
      setToken(hash.startsWith('portal/') ? hash.slice(7) || 'invalid' : '');
      show(pages.find((p) => slug(p) === hash) || 'Overview');
      setAuth(signedIn());
    };
    read();
    window.addEventListener('hashchange', read);
    return () => window.removeEventListener('hashchange', read);
  }, []);
  if (token === undefined) return <Splash />;
  if (token) return <PortalPage token={token} key={token} />;
  if (!auth) return <Login onSuccess={() => setAuth(true)} />;
  return (
    <Workspace
      page={page}
      show={show}
      logout={() => {
        signOut();
        setAuth(false);
      }}
    />
  );
}

type Scenario = { simulate: boolean; disruption: Disruption };
function Workspace({ page, show, logout }: { page: Page; show: (p: Page) => void; logout: () => void }) {
  const [state, set] = useState<State>();
  const [menu, openMenu] = useState(false);
  const [collapsed, collapse] = useState(false);
  const [dialog, setDialog] = useState<'guide' | 'alerts' | 'account' | 'dismiss'>();
  const [scenario, setScenario] = useState<Scenario>();
  const [simulation, simulate] = useState<Analysis>();
  const [compare, setCompare] = useState(false);
  const [busy, working] = useState(false);
  const [error, fail] = useState('');
  const [notice, notify] = useState('');
  const archive = Boolean(!isCloud && state?.sourceAvailable);
  const [readRevision, read] = useState(0);
  const close = () => setDialog(undefined);
  const setState = useCallback(
    (s: State) => set((prev) => (prev && prev.revision >= s.revision ? prev : s)),
    [],
  );
  const reload = useCallback(async () => {
    setState(await api<State>('/state'));
  }, [setState]);
  const run = async (task: () => Promise<void>) => {
    if (busy) return;
    working(true);
    fail('');
    try {
      await task();
    } catch (e) {
      if (!signedIn()) logout();
      else {
        fail((e as Error).message);
        void reload().catch(() => {});
      }
    } finally {
      working(false);
    }
  };
  useEffect(() => {
    void run(reload);
  }, []);
  useEffect(() => {
    if (scenario || dialog || busy || page === 'Event builder' || page === 'Recovery plans') return;
    const update = () => {
      if (!document.hidden && !document.querySelector('dialog[open]')) void reload().catch(() => {});
    };
    const timer = setInterval(update, 12000);
    window.addEventListener('focus', update);
    return () => {
      clearInterval(timer);
      window.removeEventListener('focus', update);
    };
  }, [page, scenario, dialog, busy, reload]);
  useEffect(() => {
    if (notice) {
      const timer = setTimeout(() => notify(''), 4500);
      return () => clearTimeout(timer);
    }
  }, [notice]);
  const go = (p: Page) => {
    close();
    openMenu(false);
    setCompare(false);
    show(p);
    notify('');
    if (location.hash.slice(1) !== slug(p)) location.hash = slug(p);
    window.scrollTo(0, 0);
  };
  const report = (sim = false, d: Disruption = { type: 'cold_wave' }) => {
    close();
    openMenu(false);
    setScenario({ simulate: sim, disruption: d });
  };
  const triggerWinter = (disruption: Disruption) => {
    close();
    openMenu(false);
    void run(async () => {
      await api<Analysis>('/disrupt', {
        disruption,
        revision: state?.revision,
        simulate: false,
      });
      await reload();
      go('Recovery plans');
      notify(`Triaged ${disruptionName[disruption.type]} via Strands Agent & Constraint Solver`);
    });
  };
  if (!state)
    return error ? (
      <main className="splash">
        <Brand />
        <p>{error}</p>
        <button className="btn" onClick={() => run(reload)}>
          Try again
        </button>
      </main>
    ) : (
      <Splash />
    );
  const actions: Actions = { state, setState, go, report, triggerWinter, run, busy, reload, notify };
  const { analysis, event, weather } = state;
  const sim = page === 'Simulation lab';
  const current = sim ? simulation : analysis;
  const issues = state.stakeholders.filter((s) => s.status === 'issue' || s.status === 'assistance');
  const alerts =
    !!(weather && (weather.rain >= 60 || /fog/i.test(weather.description))) ||
    !!analysis ||
    issues.length > 0;
  const MenuIcon = collapsed ? PanelLeftOpen : PanelLeftClose;
  const guide: [string, string, boolean, () => void][] = [
    [
      'Map the event',
      'Explore the 300-guest Udaipur graph across Hall-A/B (indoor heated) and Lawns.',
      true,
      () => go('Ripple graph'),
    ],
    [
      'Trigger a winter disruption',
      'Use any 1-click winter trigger in the header (Fog Delay, Cold Wave 5°C, or +25 VIPs).',
      !!analysis || state.versions.some((v) => v.plan),
      () => triggerWinter({ type: 'cold_wave', amount: 5 }),
    ],
    [
      'Review Strands & Approve',
      'Inspect the Strands Agent trace, Before/After diffs, and click Approve & Broadcast via SNS.',
      state.versions.some((v) => v.plan),
      () => go('Recovery plans'),
    ],
    [
      'Open Live Guest QR Pass',
      'Check Dadi Maa (G001) moved indoors near exit and tap I’ve Landed / Need Assistance.',
      state.event.guests_manifest?.some((g) => g.checked_in || g.needs_assistance) ?? false,
      () => go('Stakeholders'),
    ],
    [
      'Check vendor links',
      'Create a private link for Catering or Transport to collect acknowledgements.',
      state.stakeholders.some((s) => s.expiresAt),
      () => go('Stakeholders'),
    ],
  ];
  return (
    <div className={'app-shell ' + (menu ? 'show-menu ' : '') + (collapsed ? 'collapsed' : '')}>
      {menu && (
        <button aria-label="Close navigation" className="scrim" onClick={() => openMenu(false)} />
      )}
      <aside className="sidebar">
        <div className="logo">
          <button aria-label="Ripple home" onClick={() => go('Overview')}>
            <Brand />
          </button>
          <button className="icon-btn mobile" onClick={() => openMenu(false)} aria-label="Close">
            <X />
          </button>
        </div>
        <nav>
          {groups.map((group) => (
            <div className="nav-group" key={group.name}>
              <span className="nav-title">{group.name}</span>
              {group.items.map(([item, Icon]) => (
                <button
                  key={item}
                  title={item}
                  aria-label={item}
                  aria-current={page === item ? 'page' : undefined}
                  onClick={() => go(item)}
                >
                  <Icon />
                  <span>{item}</span>
                  {item === 'Disruptions' && analysis && <b>1</b>}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-base">
          {archive && (
            <a download href="/Ripple.zip" title="Download source code">
              <FileArchive />
              <span>Download code</span>
            </a>
          )}
          <button
            title="Demo guide"
            onClick={() => {
              openMenu(false);
              setDialog('guide');
            }}
          >
            <HelpCircle />
            <span>Demo guide</span>
          </button>
          <button
            title="Account details"
            onClick={() => {
              openMenu(false);
              setDialog('account');
            }}
            className="profile"
          >
            <span className="profile-pic">{isCloud ? 'OR' : 'AR'}</span>
            <span>
              <b>{isCloud ? 'Organiser' : 'Ananya Rao'}</b>
              <small>{isCloud ? 'AWS workspace' : 'Event organiser'}</small>
            </span>
            <ChevronRight />
          </button>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="top-title">
            <button
              className="icon-btn mobile"
              aria-label="Open navigation"
              onClick={() => openMenu(true)}
            >
              <Menu />
            </button>
            <button
              className="icon-btn desktop"
              aria-label="Toggle sidebar"
              onClick={() => collapse(!collapsed)}
            >
              <MenuIcon />
            </button>
            <h1>{page}</h1>
          </div>
          <div className="head-actions">
            <div className="winter-bar hidden xl:flex">
              <button
                className="trigger-btn"
                disabled={busy}
                onClick={() =>
                  triggerWinter({
                    type: 'fog_delay',
                    amount: 115,
                    note: 'Dense Udaipur fog delayed Shatabdi 12013 by +115 minutes.',
                  })
                }
              >
                <CloudFog />
                <span>Simulate Fog Delay (Train +115m)</span>
              </button>
              <button
                className="trigger-btn"
                disabled={busy}
                onClick={() =>
                  triggerWinter({
                    type: 'cold_wave',
                    amount: 5,
                    note: 'Cold wave dropped outdoor lawn temperature to 5°C (<8°C).',
                  })
                }
              >
                <ThermometerSnowflake />
                <span>Simulate Cold Wave (Temp → 5°C)</span>
              </button>
              <button
                className="trigger-btn"
                disabled={busy}
                onClick={() =>
                  triggerWinter({
                    type: 'vip_surge',
                    amount: 25,
                    note: '+25 late VIP RSVPs confirmed for evening ceremonies.',
                  })
                }
              >
                <UserPlus />
                <span>Simulate +25 VIP RSVPs</span>
              </button>
            </div>
            <button className="btn sim-btn" aria-label="Simulate" onClick={() => report(true)}>
              <FlaskConical />
              <span>Simulate</span>
            </button>
            <button className="btn primary" aria-label="Report disruption" onClick={() => report()}>
              <Zap />
              <span>Report disruption</span>
            </button>
            <div className="sep" />
            <button
              className="icon-btn bell"
              aria-label="Notifications"
              onClick={() => {
                setDialog('alerts');
                read(state.revision);
              }}
            >
              <Bell />
              {alerts && readRevision < state.revision && <i />}
            </button>
          </div>
        </header>
        <main className="content" key={page}>
          <div className="winter-bar xl:hidden">
            <button
              className="trigger-btn"
              disabled={busy}
              onClick={() =>
                triggerWinter({
                  type: 'fog_delay',
                  amount: 115,
                  note: 'Dense Udaipur fog delayed Shatabdi 12013 by +115 minutes.',
                })
              }
            >
              <CloudFog />
              <span>Simulate Fog Delay (Train +115m)</span>
            </button>
            <button
              className="trigger-btn"
              disabled={busy}
              onClick={() =>
                triggerWinter({
                  type: 'cold_wave',
                  amount: 5,
                  note: 'Cold wave dropped outdoor lawn temperature to 5°C (<8°C).',
                })
              }
            >
              <ThermometerSnowflake />
              <span>Simulate Cold Wave (Temp → 5°C)</span>
            </button>
            <button
              className="trigger-btn"
              disabled={busy}
              onClick={() =>
                triggerWinter({
                  type: 'vip_surge',
                  amount: 25,
                  note: '+25 late VIP RSVPs confirmed for evening ceremonies.',
                })
              }
            >
              <UserPlus />
              <span>Simulate +25 VIP RSVPs</span>
            </button>
          </div>
          {page === 'Overview' && <Overview {...actions} />}
          {page === 'Ripple graph' && (
            <>
              <Active {...actions} />
              <Graph
                event={analysis?.event || event}
                edit={() => go('Event builder')}
                report={(nodeId) => report(false, { type: 'custom', nodeId })}
              />
            </>
          )}
          {page === 'Event builder' && <Builder {...actions} />}
          {page === 'Stakeholders' && <Stakeholders {...actions} />}
          {page === 'Timeline' && <Timeline {...actions} />}
          {(sim || page === 'Disruptions' || page === 'Recovery plans') &&
            (!current ? (
              <StartRecovery actions={actions} simulate={sim} planner={page === 'Recovery plans'} />
            ) : page === 'Recovery plans' || (sim && compare) ? (
              <Planner
                key={JSON.stringify(current.disruption)}
                actions={actions}
                analysis={current}
                sim={sim}
                back={() => (sim ? setCompare(false) : go('Disruptions'))}
              />
            ) : (
              <Impact
                analysis={current}
                actions={actions}
                sim={sim}
                discard={() => (sim ? simulate(undefined) : setDialog('dismiss'))}
                view={() => (sim ? setCompare(true) : go('Recovery plans'))}
              />
            ))}
        </main>
      </div>
      {scenario && (
        <Report
          actions={actions}
          scenario={scenario}
          close={() => setScenario(undefined)}
          preview={(a) => {
            simulate(a);
            go('Simulation lab');
          }}
        />
      )}
      {dialog === 'alerts' && (
        <Modal title="Notifications" close={close}>
          {!alerts && <p className="muted">You’re all caught up.</p>}
          {analysis && (
            <div className="callout stack-small">
              <b>{disruptionName[analysis.disruption.type]}</b>
              <span>{analysis.affected.length} arrangements affected</span>
              <button className="text-btn" onClick={() => go('Disruptions')}>
                Review impact <ArrowRight />
              </button>
            </div>
          )}
          {issues.map((p) => (
            <button key={p.id} className="text-btn" onClick={() => go('Stakeholders')}>
              {p.name} · {labels[p.status]} <ArrowRight />
            </button>
          ))}
          {weather && (weather.rain >= 60 || /fog/i.test(weather.description)) && (
            <div className="stack-small">
              <h3 className="flex items-center gap-2">
                <CloudRain />
                {weather.description}
              </h3>
              <p>
                {weather.rain}% chance of rain in {event.city} ·{' '}
                {weather.source === 'demo' ? 'Sample forecast' : 'Open-Meteo'}
              </p>
              <button
                className="text-btn"
                onClick={() => report(true, { type: /fog/i.test(weather.description) ? 'fog' : 'rain' })}
              >
                Simulate impact <ArrowRight />
              </button>
            </div>
          )}
        </Modal>
      )}
      {dialog === 'guide' && (
        <Modal title="Demo guide" close={close} wide>
          <p className="muted">
            {isCloud
              ? 'AWS workspace. Check the planner source for each analysis.'
              : 'Local demo · Plans use the venue catalogue and local validation rules. AWS calls are disabled.'}
          </p>
          <div className="guide">
            {guide.map(([title, detail, done, open], i) => (
              <button key={title} onClick={open}>
                <b>
                  {done ? <CircleCheck /> : i + 1}
                  {title}
                </b>
                <span>{detail}</span>
                <ChevronRight />
              </button>
            ))}
          </div>
          {archive && (
            <a className="btn primary" download href="/Ripple.zip">
              <FileArchive />
              Download the project
            </a>
          )}
        </Modal>
      )}
      {dialog === 'account' && (
        <Modal title="Workspace details" close={close}>
          <p>
            {isCloud
              ? 'Signed in with Amazon Cognito.'
              : 'Ananya Rao is the sample organiser in this local demo. No AWS credentials are required.'}
          </p>
          <p className="callout">
            {isCloud
              ? 'Events are stored in DynamoDB. Only share scoped portal links with vendors.'
              : 'This demo uses SQLite and a local recovery planner. Anyone with access to the demo can manage the event. Use sample data only.'}
          </p>
          {isCloud ? (
            <button className="btn" onClick={logout}>
              <LogOut />
              Sign out
            </button>
          ) : (
            <button className="btn" onClick={() => setDialog('guide')}>
              <LifeBuoy />
              Demo guide
            </button>
          )}
        </Modal>
      )}
      {dialog === 'dismiss' && (
        <Modal title="Dismiss this report?" close={close}>
          <p>
            The pending plans will be removed. Approved arrangements and history will stay unchanged.
          </p>
          <div className="actions">
            <button className="btn" onClick={close}>
              Cancel
            </button>
            <button
              disabled={busy}
              className="btn danger"
              onClick={() =>
                run(async () => {
                  setState(
                    await api<State>('/analysis?revision=' + state.revision, undefined, 'DELETE'),
                  );
                  close();
                  go('Overview');
                })
              }
            >
              Dismiss
            </button>
          </div>
        </Modal>
      )}
      {notice && (
        <div className="toast" role="status">
          <CircleCheck />
          {notice}
        </div>
      )}
      {error && (
        <Modal title="Couldn’t complete that action" close={() => fail('')}>
          <p>{error}</p>
          <button className="btn" onClick={() => fail('')}>
            Close
          </button>
        </Modal>
      )}
    </div>
  );
}
