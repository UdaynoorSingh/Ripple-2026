import { getToken, apiBase } from './auth';
export async function request(
  path: string,
  body?: unknown,
  method = body === undefined ? 'GET' : 'POST',
  guestToken?: string,
) {
  const headers: Record<string, string> = {};
  if (path.startsWith('/pass/')) {
    if (guestToken) headers.Authorization = 'RipplePass ' + guestToken;
  } else if (!path.startsWith('/portal/')) {
    const token = await getToken();
    if (token) headers.Authorization = 'Bearer ' + token;
  }
  if (body !== undefined)
    headers['Content-Type'] = body instanceof File ? body.type : 'application/json';
  const response = await fetch(apiBase + '/api' + path, {
    method,
    headers,
    cache: 'no-store',
    body: body instanceof File ? body : JSON.stringify(body),
    signal: AbortSignal.timeout(40000),
  });
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}));
    throw new Error(
      typeof detail === 'string'
        ? detail
        : (detail?.[0]?.msg ?? 'Request failed (' + response.status + '). Please try again.'),
    );
  }
  return response;
}
export async function api<T>(path: string, body?: unknown, method?: string, guestToken?: string): Promise<T> {
  const response = await request(path, body, method, guestToken);
  return response.json();
}
export const prettyDate = (date: string) =>
  new Date(date + 'T12:00:00').toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
export const clock = (time: string) =>
  new Date('2000-01-01T' + time).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
export const stamp = (date: string) =>
  new Date(date).toLocaleString('en-IN', {
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
    timeZone: 'Asia/Kolkata',
  }) + ' IST';
export const money = (n: number) => '₹' + n.toLocaleString('en-IN');
export const labels = {
  ok: 'Unaffected',
  warning: 'Needs adjustment',
  critical: 'Critical',
  resolved: 'Resolved',
  accepted: 'Accepted',
  pending: 'Pending',
  issue: 'Issue reported',
  assistance: 'Help requested',
};
export const disruptionName = {
  fog_delay: 'Fog delay (Shatabdi 12013)',
  cold_wave: 'Cold wave (< 8°C)',
  vip_surge: '+25 VIP RSVPs',
  rain: 'Heavy rainfall',
  fog: 'Dense fog',
  guests: 'Extra guests',
  vendor: 'Vendor cancellation',
  delay: 'Event delay',
  budget: 'Budget cut',
  custom: 'Custom change',
};
