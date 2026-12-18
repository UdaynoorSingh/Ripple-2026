export type Arrangement = {
  id: string;
  label: string;
  detail: string;
  status: 'ok' | 'warning' | 'critical' | 'resolved';
};

export type Zone = {
  id: string;
  name: string;
  kind: 'INDOOR_HEATED' | 'OUTDOOR_EXPOSED';
  max_capacity: number;
  heaters: number;
  near_exit: boolean;
  wheelchair_accessible: boolean;
};

export type GuestRecord = {
  id: string;
  name: string;
  family_group: string;
  elderly: boolean;
  wheelchair: boolean;
  vip: boolean;
  zone_id: string;
  table_id: string;
  arrival_leg: string;
  shuttle_wave: string;
  checked_in: boolean;
  needs_assistance: boolean;
  alert_reason: string;
};

export type ShuttleWave = {
  id: string;
  train_leg: string;
  scheduled_time: string;
  max_seats: number;
  vans: number;
  fog_buffer_min: number;
  guest_ids: string[];
};

export type TimelineTask = {
  id: string;
  title: string;
  node_id: string;
  start_time: string;
  day_offset?: number;
  duration_min: number;
  depends_on: string[];
  status: 'ok' | 'warning' | 'critical' | 'resolved';
};

export type HealthStatus = 'Green' | 'Amber' | 'Red';
export type HealthPill = { label: string; status: HealthStatus; detail: string };
export type EventHealth = {
  seating_heaters: HealthPill;
  guest_arrivals: HealthPill;
  catering_shuttles: HealthPill;
};

export type EventPlan = {
  name: string;
  venue: string;
  city: string;
  date: string;
  time: string;
  guests: number;
  budget: number;
  minutes: number;
  capacity: number;
  indoorCapacity: number;
  accessible: boolean;
  temperature?: number;
  resources: string[];
  requiredResources: string[];
  unavailable: string[];
  nodes: Arrangement[];
  edges: [string, string][];
  zones?: Zone[];
  guests_manifest?: GuestRecord[];
  exclude_pairs?: [string, string][];
  shuttles?: ShuttleWave[];
  timeline_tasks?: TimelineTask[];
};

export type Disruption = {
  type:
    | 'fog_delay'
    | 'cold_wave'
    | 'vip_surge'
    | 'rain'
    | 'fog'
    | 'guests'
    | 'vendor'
    | 'delay'
    | 'budget'
    | 'custom';
  nodeId?: string;
  taskId?: string;
  amount?: number;
  note?: string;
};

export type GuestMoveDiff = {
  id: string;
  name: string;
  elderly: boolean;
  wheelchair: boolean;
  from_zone: string;
  from_table: string;
  to_zone: string;
  to_table: string;
  reason: string;
};

export type ZoneDiff = {
  name: string;
  kind: 'INDOOR_HEATED' | 'OUTDOOR_EXPOSED';
  before: number;
  after: number;
  max_capacity: number;
  heaters: number;
};

export type TimelineShift = {
  id: string;
  title: string;
  before_time: string;
  after_time: string;
  shift_min: number;
};

export type ShuttleUpdate = {
  id: string;
  train_leg: string;
  before_time: string;
  after_time: string;
  passengers: number;
  vans: number;
  max_seats: number;
  fog_buffer_min: number;
};

export type PlanDiffs = {
  new_guests?: number;
  outdoor_after?: number;
  guests_moved_count: number;
  guests_moved_sample: GuestMoveDiff[];
  unchanged_guests: number;
  zone_counts: Record<string, ZoneDiff>;
  timeline_shifts: TimelineShift[];
  shuttle_updates: ShuttleUpdate[];
  exclude_pairs_verified: number;
  heater_kw?: number;
  available_kw?: number;
  elderly_wheelchair_indoor: number;
};

export type ToolTraceItem = {
  tool: string;
  status: string;
  summary: string;
};

export type StakeholderPacket = {
  stakeholder_id: string;
  name: string;
  role: string;
  node_id: string;
  channel: string;
  message: string;
  en: string;
  hi: string;
};

export type CouncilStep = {
  runtime?: string;
  duration_ms?: number;
  agent: 'Forecaster' | 'Optimizer' | 'Comms';
  step: number;
  tool: string;
  summary: string;
  timestamp: string;
  source: 'bedrock' | 'local';
  advice?: string;
};

type Range = { low: number; high: number };
export type Risk = {
  source: 'open-meteo-live' | 'offline-fallback';
  is_stale: boolean;
  last_updated: string | null;
  data_age_minutes: number | null;
  temperature_c: number;
  scenario_override: boolean;
  zones: Record<string, Range & { thermal_risk_score: number; occupied: number }>;
  arrival_legs: Record<string, Range & { fog_delay_probability: number }>;
  flags: { target: string; level: HealthStatus; score: number }[];
};

export type AgentTriage = {
  tool_calls?: number;
  source: string;
  sdk: string;
  executive_summary: string;
  tool_trace: ToolTraceItem[];
  stakeholder_packets: StakeholderPacket[];
};

export type Check = { name: string; passed: boolean; detail: string };

export type Plan = {
  plan_variant?: 'min_churn' | 'zero_cold_risk';
  moved_guests?: number;
  unchanged_guests?: number;
  delay_minutes?: number;
  comfort_score?: number;
  cost_impact?: number;
  stakeholder_packets?: StakeholderPacket[];
  guest_packets?: { guest_id: string; name: string; en: string; hi: string }[];
  id: string;
  title: string;
  summary: string;
  cost: number;
  minutes: number;
  affected: number;
  risk: 'Low' | 'Medium' | 'High';
  checks: Check[];
  eligible: boolean;
  violations?: string[];
  execution_ms?: number;
  severity?: HealthStatus;
  diffs?: PlanDiffs;
  changes: Record<string, string>;
  revisionOf?: string;
};

export type Analysis = {
  ml_risk?: Risk;
  council_trace?: CouncilStep[];
  incident?: { guest_delta: number; delay_minutes: number; timeline_node?: string;
    vendor?: string; zone?: string; arrival_leg?: string; types: string[] };
  planId?: string;
  disruption: Disruption;
  event: EventPlan;
  affected: string[];
  plans: Plan[];
  source: 'local' | 'bedrock';
  severity?: HealthStatus;
  execution_ms?: number;
  agent?: AgentTriage;
  stepFunctionsExecutionArn?: string;
  message?: string;
};

export type Version = {
  version: number;
  title: string;
  createdAt: string;
  event: EventPlan;
  plan?: Plan;
};

export type ResponseStatus = 'pending' | 'accepted' | 'issue' | 'assistance';

export type Stakeholder = {
  id: string;
  name: string;
  role: string;
  nodeId: string;
  status: ResponseStatus;
  history: { status: ResponseStatus; note: string; createdAt: string; version: number }[];
  expiresAt?: string | null;
};

export type Portal = {
  name: string;
  role: string;
  eventName: string;
  venue: string;
  date: string;
  time: string;
  version: number;
  previous: string;
  current: string;
  status: ResponseStatus;
  history: Stakeholder['history'];
  expiresAt: string;
};

export type GuestPass = {
  guest_id: string;
  name: string;
  family_group: string;
  elderly: boolean;
  wheelchair: boolean;
  vip: boolean;
  event_name: string;
  venue: string;
  city: string;
  date: string;
  time: string;
  version: number;
  zone_id: string;
  zone_name: string;
  zone_kind: 'INDOOR_HEATED' | 'OUTDOOR_EXPOSED';
  heaters: number;
  near_exit: boolean;
  table_id: string;
  arrival_leg: string;
  shuttle_wave: string;
  shuttle_time: string;
  fog_buffer_min: number;
  ceremony_schedule: { id: string; title: string; start_time: string; day_offset?: number; status: string }[];
  checked_in: boolean;
  needs_assistance: boolean;
  alert_reason: string;
  qr_payload: string;
};

export type Weather = {
  temperature: number;
  rain: number;
  description: string;
  source: 'demo' | 'live';
  updatedAt: string;
  location?: string;
  stale?: boolean;
};

export type Attachment = { id: string; name: string; size: number; createdAt: string };

export type State = {
  ml_risk?: Risk;
  sourceAvailable?: boolean;
  event: EventPlan;
  revision: number;
  version: number;
  analysis: Analysis | null;
  stakeholders: Stakeholder[];
  versions: Version[];
  weather: Weather | null;
  documents: Attachment[];
  manifests?: Attachment[];
  health?: EventHealth;
};

export type Page =
  | 'Overview'
  | 'Ripple graph'
  | 'Event builder'
  | 'Stakeholders'
  | 'Timeline'
  | 'Disruptions'
  | 'Recovery plans'
  | 'Simulation lab';

export type Actions = {
  state: State;
  setState: (s: State) => void;
  reload: () => Promise<void>;
  go: (page: Page) => void;
  report: (simulate?: boolean, disruption?: Disruption) => void;
  triggerWinter: (disruption: Disruption) => void;
  submitIncident: (text: string) => void;
  publishPreview: (preview: Analysis, variant?: string) => void;
  openPass: () => void;
  busy: boolean;
  run: (request: () => Promise<void>) => Promise<void>;
  notify: (text: string) => void;
};
