'use client';
import { useEffect, useState } from 'react';
import { Brand } from '../../components/Shared';
import { GuestPassCard } from '../../components/GuestPass';
import { isCloud } from '../../lib/auth';

export default function PassStandalonePage() {
  const [link, setLink] = useState<{ id: string; token: string }>();
  useEffect(() => {
    const read = () => {
      const fragment = window.location.hash.slice(1);
      const id = new URLSearchParams(location.search).get('guestId') ||
        (/^[\w-]+$/.test(fragment) ? fragment : isCloud ? '' : 'G001');
      setLink({ id, token: new URLSearchParams(fragment).get('pass') || '' });
    };
    read();
    window.addEventListener('hashchange', read);
    return () => window.removeEventListener('hashchange', read);
  }, []);
  return (
    <main className="portal stack">
      <div className="split">
        <Brand />
        <span className="overline">Guest mobile pass</span>
      </div>
      {link && (link.id && (!isCloud || link.token)
        ? <GuestPassCard key={link.id + link.token} guestId={link.id} token={link.token} />
        : <p className="error">Please open the private link from your organiser.</p>)}
    </main>
  );
}
