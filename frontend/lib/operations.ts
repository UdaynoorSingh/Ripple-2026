import type { EventPlan, TimelineShift, TimelineTask } from './types';

/** Traverse once. Keep just the first parent so a shortest chain can be rebuilt on demand. */
export function traceImpact(event: Pick<EventPlan, 'nodes' | 'edges'>, origin: string, upstream = false) {
  const adjacency = new Map(event.nodes.map(n => [n.id, [] as string[]]));
  for (const [a, b] of event.edges) {
    if (!adjacency.has(a) || !adjacency.has(b)) throw new Error('An arrangement link is missing an endpoint.');
    adjacency.get(upstream ? b : a)!.push(upstream ? a : b);
  }
  if (!adjacency.has(origin)) throw new Error('Choose an arrangement in this event.');
  const parent = new Map<string, string>();
  const distance = new Map([[origin, 0]]);
  const queue = [origin];
  for (let i = 0; i < queue.length; i++) {
    const current = queue[i];
    for (const next of adjacency.get(current)!) {
      if (distance.has(next)) continue;
      parent.set(next, current);
      distance.set(next, distance.get(current)! + 1);
      queue.push(next);
    }
  }
  function pathTo(id: string) {
    if (!distance.has(id)) return [];
    const path = [id];
    while (id !== origin) {
      id = parent.get(id)!;
      path.push(id);
    }
    return path.reverse();
  }
  return { visited: queue.slice(1), distance, pathTo };
}

export function timeLabel(value: number) {
  const day = Math.floor(value / 1440);
  const hour = Math.floor(value / 60) % 24;
  return String(hour).padStart(2, '0') + ':' + String(value % 60).padStart(2, '0') + (day ? ' +' + day + 'd' : '');
}

function startMinute(time: string) {
  if (!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(time)) throw new Error('Check the start time of each stage.');
  const [h, m] = time.split(':').map(Number);
  return h * 60 + m;
}

export type ScheduleRow = TimelineTask & {
  start: number;
  projected: number;
  shift: number;
  slack: number;
  free: number;
  children: string[];
  cause?: string;
};

type Delay = { id: string; minutes: number } | { shifts: TimelineShift[] };

/** Kahn's topological sort, followed by forward and backward passes on a finish-to-start DAG.
 * Clock times are release constraints. No task may start earlier than its published time.
 * Keep absolute minutes so elapsed times remain meaningful after midnight.
 */
export function schedule(tasks: TimelineTask[], delay?: Delay) {
  if (!tasks.length) throw new Error('No ceremony stages are scheduled.');
  const byId = new Map<string, ScheduleRow>();
  for (const task of tasks) {
    if (!task.id || byId.has(task.id)) throw new Error('Each stage needs a unique ID.');
    if (!Number.isInteger(task.duration_min) || task.duration_min <= 0)
      throw new Error('Each stage needs a positive duration.');
    byId.set(task.id, { ...task, start: startMinute(task.start_time) + 1440 * (task.day_offset || 0), children: [],
      projected: 0, shift: 0, slack: 0, free: 0 });
  }
  const remaining = new Map<string, number>();
  const order: ScheduleRow[] = [];
  for (const row of byId.values()) {
    const deps = new Set(row.depends_on);
    if (!deps.size) order.push(row);
    remaining.set(row.id, deps.size);
    for (const id of deps) {
      const before = byId.get(id);
      if (!before) throw new Error('A required earlier stage is missing. Check the ceremony schedule.');
      before.children.push(row.id);
    }
  }

  const requested = new Map<string, number>();
  if (delay && 'shifts' in delay) {
    for (const s of delay.shifts) requested.set(s.id, s.shift_min);
  } else if (delay) requested.set(delay.id, delay.minutes);
  for (const [id, minutes] of requested)
    if (!byId.has(id) || !Number.isSafeInteger(minutes) || minutes < 0)
      throw new Error('Choose a scheduled stage and enter a whole number of minutes.');

  let finish = 0, projectedFinish = 0, first = Infinity;
  for (let i = 0; i < order.length; i++) {
    const row = order[i];
    for (const id of row.depends_on) {
      const predecessor = byId.get(id)!;
      if (row.start < predecessor.start + predecessor.duration_min)
        throw new Error('Two dependent stages overlap. Check the approved start times.');
    }
    row.projected = row.start + (requested.get(row.id) || 0);
    for (const id of row.depends_on) {
      const predecessor = byId.get(id)!;
      const ready = predecessor.projected + predecessor.duration_min;
      if (ready > row.projected || (ready === row.projected && ready > row.start && delay && 'shifts' in delay)) {
        row.projected = ready;
        row.cause = id;
      }
    }
    row.shift = row.projected - row.start;
    first = Math.min(first, row.start);
    finish = Math.max(finish, row.start + row.duration_min);
    projectedFinish = Math.max(projectedFinish, row.projected + row.duration_min);
    for (const child of row.children) {
      const count = remaining.get(child)! - 1;
      remaining.set(child, count);
      if (count === 0) order.push(byId.get(child)!);
    }
  }
  if (order.length !== tasks.length)
    throw new Error('The schedule contains a dependency loop. Resolve it before testing a delay.');

  // Latest legal starts are bounded by every successor and the planned finish.
  for (let i = order.length - 1; i >= 0; i--) {
    const row = order[i];
    let nextStart = finish, latest = finish;
    for (const id of row.children) {
      const child = byId.get(id)!;
      nextStart = Math.min(nextStart, child.start);
      latest = Math.min(latest, child.start + child.slack);
    }
    row.slack = latest - row.duration_min - row.start;
    row.free = nextStart - row.duration_min - row.start;
  }
  return { rows: order, byId, first, finish, projectedFinish,
    changed: order.filter(r => r.shift > 0), overrun: projectedFinish - finish };
}


/** Token prefix index. Use guest IDs as keys so namesakes stay distinct. */
export function guestIndex<T extends { id: string; name: string }>(guests: T[]) {
  type Trie = { children: Map<string, Trie>; matches: Set<T> };
  const node = (): Trie => ({ children: new Map(), matches: new Set() });
  const root = node();
  const words = (s: string) => s.normalize('NFKC').toLowerCase().match(/[\p{L}\p{M}\p{N}]+/gu) || [];
  for (const guest of guests) {
    for (const token of words(guest.id + ' ' + guest.name)) {
      let branch = root;
      for (const ch of token) {
        if (!branch.children.has(ch)) branch.children.set(ch, node());
        branch = branch.children.get(ch)!;
        branch.matches.add(guest);
      }
    }
  }
  return (query: string) => {
    const buckets: Set<T>[] = [];
    for (const token of words(query)) {
      let branch = root;
      for (const ch of token) {
        const next = branch.children.get(ch);
        if (!next) return [];
        branch = next;
      }
      buckets.push(branch.matches);
    }
    if (!buckets.length) return [];
    const smallest = buckets.reduce((a, b) => a.size <= b.size ? a : b);
    return Array.from(smallest).filter(guest => buckets.every(bucket => bucket.has(guest)));
  };
}

/** Extract a guest ID from either a Ripple mobile pass URL or a RIPPLE: payload string. */
export function extractGuestIdFromQr(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (/^RIPPLE:/i.test(trimmed)) {
    const parts = trimmed.split(':');
    return parts[2] ? parts[2].trim().toUpperCase() : null;
  }
  try {
    const url = new URL(trimmed, 'http://localhost');
    const id = url.searchParams.get('guestId');
    if (id) return id.trim().toUpperCase();
  } catch {
    // Fall back to direct ID matching below.
  }
  return /^(?:G|VIP|RSVP)\d+$/i.test(trimmed) ? trimmed.toUpperCase() : null;
}
