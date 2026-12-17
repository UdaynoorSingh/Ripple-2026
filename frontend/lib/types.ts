export type Arrangement = {
  id: string;
  label: string;
  detail: string;
  status: 'ok' | 'warning' | 'critical' | 'resolved';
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
  resources: string[];
  requiredResources: string[];
  unavailable: string[];
  nodes: Arrangement[];
  edges: [string, string][];
};
export type Disruption = {
  type: 'rain' | 'fog' | 'guests' | 'vendor' | 'delay' | 'budget' | 'custom';
  nodeId?: string;
  amount?: number;
  note?: string;
};
export type Analysis = {
  disruption: Disruption;
  event: EventPlan;
  affected: string[];
  plans: Plan[];
  source: 'local' | 'bedrock';
  message?: string;
};
export type Check = { name: string; passed: boolean; detail: string };
export type Plan = {
  id: string;
  title: string;
  summary: string;
  cost: number;
  minutes: number;
  affected: number;
  risk: 'Low' | 'Medium' | 'High';
  checks: Check[];
  eligible: boolean;
  changes: Record<string, string>;
  revisionOf?: string;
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
export type Weather = {
  temperature: number;
  rain: number;
  description: string;
  source: 'demo' | 'live';
  updatedAt: string;
  location?: string;
};
export type Attachment = { id: string; name: string; size: number; createdAt: string };
export type State = {
  sourceAvailable?: boolean;
  event: EventPlan;
  revision: number;
  version: number;
  analysis: Analysis | null;
  stakeholders: Stakeholder[];
  versions: Version[];
  weather: Weather | null;
  documents: Attachment[];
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
  busy: boolean;
  run: (request: () => Promise<void>) => Promise<void>;
  notify: (text: string) => void;
};
