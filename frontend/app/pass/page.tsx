'use client';
import { useEffect, useState } from 'react';
import { Brand } from '../../components/Shared';
import { GuestPassCard } from '../../components/Stakeholders';

export default function PassStandalonePage() {
  const [guestId, setGuestId] = useState('G001');
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const id = params.get('guestId') || window.location.hash.replace(/^#/, '');
    if (id) setGuestId(id);
  }, []);
  return (
    <main className="portal stack">
      <div className="split">
        <Brand />
        <span className="overline">Guest mobile pass</span>
      </div>
      <GuestPassCard guestId={guestId} />
    </main>
  );
}
