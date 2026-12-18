'use client';
import { useEffect, useState, useCallback } from 'react';
import {
  LayoutDashboard,
  Search,
  Ticket,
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
  type LucideIcon,
} from 'lucide-react';
import type { Page, Actions, State, Disruption, Analysis, CouncilStep } from '../lib/types';
import { api, request, labels, disruptionName } from '../lib/api';
import { signedIn, signOut, isCloud } from '../lib/auth';
import { Brand, Modal } from '../components/Shared';
import Login from '../components/Login';
import Overview, { Active } from '../components/Overview';
import Graph from '../components/Graph';
import { Report, Impact, Planner, StartRecovery, CouncilFeed } from '../components/Recovery';
import { PortalPage, Stakeholders } from '../components/Stakeholders';
import Timeline from '../components/Timeline';
import WorkspaceSearch from '../components/WorkspaceSearch';
import Builder from '../components/Builder';

const groups: { name: string; items: [Page, LucideIcon][] }[] = [
  {
    name: 'Workspace',
    items: [
      ['Overview', LayoutDashboard],
      ['Ripple graph', Network],
      ['Timeline', History],
      ['Stakeholders', UsersRound],
      ['Event builder', CalendarCog],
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
  const [dialog, setDialog] = useState<'guide' | 'alerts' | 'account' | 'dismiss' | 'search'>();
  useEffect(() => {
    function shortcuts(e: KeyboardEvent) {
      if (e.key === 'Escape' && menu) openMenu(false);
      if (e.key.toLowerCase() === 'k' && (e.ctrlKey || e.metaKey) && !document.querySelector('dialog[open]')) {
        e.preventDefault();
        openMenu(false);
        setDialog('search');
      }
    }
    const wide = window.matchMedia('(min-width: 961px)');
    const dismiss = () => { if (wide.matches) openMenu(false); };
    window.addEventListener('keydown', shortcuts);
    wide.addEventListener('change', dismiss);
    return () => {
      window.removeEventListener('keydown', shortcuts);
      wide.removeEventListener('change', dismiss);
    };
  }, [menu]);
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
    (s: State) => set((prev) => (prev && prev.revision > s.revision ? prev : s)),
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
    let mounted = true;
    void reload().catch((e: Error) => {
      if (!mounted) return;
      if (!signedIn()) logout();
      else fail(e.message);
    });
    return () => { mounted = false; };
  }, [reload, logout]);
  const revision = state?.revision;
  useEffect(() => {
    if (!revision || scenario || dialog || busy || page === 'Event builder' || page === 'Recovery plans') return;
    let inFlight = false;
    const update = () => {
      if (inFlight || document.hidden || document.querySelector('dialog[open]')) return;
      inFlight = true;
      type Tick = Pick<State, 'revision' | 'ml_risk'> & { unchanged: true };
      void api<State | Tick>('/state?since=' + revision).then((result) => {
        if (!('unchanged' in result)) return setState(result);
        set(prev => {
          if (!prev || prev.revision !== result.revision) return prev;
          if (prev.ml_risk?.data_age_minutes === result.ml_risk?.data_age_minutes &&
              prev.ml_risk?.is_stale === result.ml_risk?.is_stale) return prev;
          return { ...prev, ml_risk: result.ml_risk };
        });
      }).catch(() => {}).finally(() => { inFlight = false; });
    };
    const timer = setInterval(update, 12000);
    window.addEventListener('focus', update);
    return () => {
      clearInterval(timer);
      window.removeEventListener('focus', update);
    };
  }, [page, scenario, dialog, busy, revision, setState]);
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
    setPassTab(false);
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
  const [drawer, setDrawer] = useState(false);
  const [steps, setSteps] = useState<CouncilStep[]>([]);
  const [planning, setPlanning] = useState(false);
  const [preview, setPreview] = useState<Analysis>();
  const [preferred, setPreferred] = useState<string>();
  const [passTab, setPassTab] = useState<boolean | string>(false);
  const [passKey, refreshPass] = useState(0);
  const startCouncil = (input: { text: string } | { disruption: Disruption }, dryRun: boolean, variant?: string) => {
    if (busy || !state) return;
    close();
    openMenu(false);
    setDrawer(true);
    setPreview(undefined);
    setPreferred(variant);
    setSteps([]);
    setPlanning(true);
    void run(async () => {
      try {
        const route = 'text' in input ? '/incident' : '/disrupt';
        const response = await request(route + (isCloud ? '' : '?stream=true'), {
          ...input, revision: state.revision, simulate: dryRun,
        });
        let result: Analysis | undefined;
        if (response.headers.get('content-type')?.includes('ndjson') && response.body) {
          const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
          let buffer = '';
          for (;;) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += value;
            const rows = buffer.split('\n');
            buffer = rows.pop() || '';
            for (const row of rows) {
              const entry = JSON.parse(row);
              if (entry.error) throw new Error(entry.error);
              if (entry.step) setSteps((before) => [...before, entry.step]);
              if (entry.analysis) result = entry.analysis;
            }
          }
        } else {
          result = await response.json();
        }
        if (!result) throw new Error('The connection was interrupted. Review the current report before retrying.');
        if (dryRun) {
          setPreview(result);
          simulate(result);
        } else {
          await reload();
        }
      } catch (err) {
        setDrawer(false);
        throw err;
      } finally {
        setPlanning(false);
      }
    });
  };
  const triggerWinter = (disruption: Disruption) => startCouncil({ disruption }, true);
  const submitIncident = (text: string) => startCouncil({ text }, Boolean(state?.analysis));
  const publishPreview = (a: Analysis, variant?: string) => {
    const { type, taskId, amount, nodeId, note } = a.disruption;
    startCouncil(a.incident && !taskId ? { text: note || '' } :
      { disruption: { type, amount, taskId, nodeId, note } }, false, variant);
  };
  const chooseGuest = (target: string | true) => {
    go('Stakeholders');
    setPassTab(target);
    refreshPass(current => current + 1);
  };
  const openPass = () => chooseGuest(true);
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
  const actions: Actions = { state, setState, go, report, triggerWinter, submitIncident, publishPreview, openPass, run, busy, reload, notify };
  const { analysis, event, weather } = state;
  const drawerAnalysis = preview || analysis;
  const sim = page === 'Simulation lab';
  const current = sim ? simulation : analysis;
  const issues = state.stakeholders.filter((s) => s.status === 'issue' || s.status === 'assistance');
  const requests = event.guests_manifest?.filter(g => g.needs_assistance).length || 0;
  const alerts =
    requests > 0 ||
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
      'Preview a 5°C cold wave. Choose Use this report to make it the current incident.',
      !!analysis || state.versions.some((v) => v.plan),
      () => triggerWinter({ type: 'cold_wave', amount: 5 }),
    ],
    [
      'Review Strands & Approve',
      'Compare both plans, read the council notes and check the bilingual drafts before approval.',
      state.versions.some((v) => v.plan),
      () => go('Recovery plans'),
    ],
    [
      'Open Live Guest QR Pass',
      'Check Dadi Maa’s assigned table and shuttle. Use the pass to request assistance.',
      state.event.guests_manifest?.some((g) => g.id === 'G001' && g.checked_in) ?? false,
      openPass,
    ],
    [
      'Check vendor links',
      'Create a private link for Catering or Transport to collect acknowledgements.',
      state.stakeholders.some((s) => s.expiresAt),
      () => go('Stakeholders'),
    ],
    [
      'Test a delay',
      'Select a stage on the timeline to see its buffer and how a delay affects the finish.',
      false,
      () => go('Timeline'),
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
        <nav aria-label="Workspace">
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
      <div className="main" inert={menu}>
        <header className="topbar">
          <div className="top-title">
            <button
              className="icon-btn mobile"
              aria-label="Open navigation"
              aria-expanded={menu}
              onClick={() => openMenu(true)}
            >
              <Menu />
            </button>
            <button
              className="icon-btn desktop"
              aria-label="Toggle sidebar"
              aria-expanded={!collapsed}
              onClick={() => collapse(!collapsed)}
            >
              <MenuIcon />
            </button>
            <h1>{page}</h1>
          </div>
          <div className="head-actions">
            <button className="search-toggle" aria-label="Search workspace" aria-keyshortcuts="Control+k Meta+k"
              title="Search pages and guests" onClick={() => setDialog('search')}>
              <Search size={17} /><span>Search</span><kbd>Ctrl K</kbd>
            </button>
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
          {page === 'Stakeholders' && <Stakeholders key={passKey} {...actions} pass={passTab} onPassChange={setPassTab} />}
          {page === 'Timeline' && <Timeline {...actions} />}
          {(sim || page === 'Disruptions' || page === 'Recovery plans') &&
            (!current ? (
              <StartRecovery actions={actions} simulate={sim} planner={page === 'Recovery plans'} />
            ) : page === 'Recovery plans' || (sim && compare) ? (
              <Planner
                key={sim ? JSON.stringify(current.disruption) : state.revision}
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
        <nav className="bottom-nav" aria-label="Quick access">
          <button onClick={() => go('Overview')} aria-label="Go to overview" aria-current={page === 'Overview' ? 'page' : undefined}><LayoutDashboard />Home</button>
          <button onClick={() => go('Ripple graph')} aria-label="Go to graph" aria-current={page === 'Ripple graph' ? 'page' : undefined}><Network />Graph</button>
          <button onClick={() => go('Timeline')} aria-label="Go to timeline" aria-current={page === 'Timeline' ? 'page' : undefined}><History />Timeline</button>
          <button onClick={() => go('Recovery plans')} aria-label="Go to plans" aria-current={page === 'Recovery plans' ? 'page' : undefined}><ShieldCheck />Plans</button>
          <button onClick={openPass} aria-label="Go to guest passes" aria-current={page === 'Stakeholders' && passTab ? 'page' : undefined}><Ticket />Passes</button>
        </nav>
      </div>
      {dialog === 'search' && <WorkspaceSearch pages={groups.flatMap(g => g.items)}
        guests={event.guests_manifest || []} close={close} go={go} guest={chooseGuest} />}
      {drawer && (
        <Modal title={preview ? 'Simulation · No changes saved' : 'Recovery council'} drawer close={() => setDrawer(false)}>
          {planning ? (
            <div className="stack">
              <p role="status">Checking the forecast, seating and schedule…</p>
              <CouncilFeed steps={steps} />
            </div>
          ) : drawerAnalysis && (
            <Planner key={state.revision} actions={{ ...actions, go: (p) => { setDrawer(false); go(p); } }}
              analysis={drawerAnalysis} sim={!!preview} preferred={preferred}
              back={() => { setDrawer(false); go(preview ? 'Simulation lab' : 'Disruptions'); }} />
          )}
        </Modal>
      )}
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
          {requests > 0 && (
            <button className="text-btn" onClick={openPass}>
              {requests} guest assistance {requests === 1 ? 'request' : 'requests'} <ArrowRight />
            </button>
          )}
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
