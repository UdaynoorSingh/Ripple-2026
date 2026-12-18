import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowUpRight, Search, Ticket, type LucideIcon } from 'lucide-react';
import { guestIndex } from '../lib/operations';
import type { GuestRecord, Page } from '../lib/types';
import { Modal } from './Shared';

export default function WorkspaceSearch({ pages, guests, close, go, guest }: {
  pages: [Page, LucideIcon][];
  guests: GuestRecord[];
  close: () => void;
  go: (page: Page) => void;
  guest: (id: string) => void;
}) {
  const [query, setQuery] = useState('');
  const [highlight, setHighlight] = useState(0);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const frame = requestAnimationFrame(() => field.current?.focus());
    return () => cancelAnimationFrame(frame);
  }, []);
  const lookup = useMemo(() => guestIndex(guests), [guests]);
  const term = query.trim().toLowerCase();
  const matches = lookup(term);
  const options = [
    ...pages.filter(([title]) => title.toLowerCase().includes(term))
      .map(([name, icon]) => ({ name, icon, meta: 'Page', open: () => go(name) })),
    ...matches.map(g => ({ name: g.name, icon: Ticket, meta: g.id + ' · ' + g.table_id, open: () => guest(g.id) })),
  ];
  const active = Math.min(highlight, options.length - 1);
  return (
    <Modal title="Search workspace" close={close}>
      <div className="workspace-search">
        <label>
          <Search size={18} />
          <input ref={field} placeholder="Page, guest name or ID" role="combobox" aria-label="Search pages and guests"
            aria-controls="workspace-matches" aria-expanded aria-autocomplete="list"
            aria-activedescendant={active < 0 ? undefined : 'match-' + active}
            value={query} onChange={e => { setQuery(e.target.value); setHighlight(0); }}
            onKeyDown={e => {
              if (active < 0 || e.nativeEvent.isComposing) return;
              if (e.key === 'Enter') { e.preventDefault(); options[active].open(); }
              if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                e.preventDefault();
                const next = (active + (e.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length;
                setHighlight(next);
                document.getElementById('match-' + next)?.scrollIntoView({ block: 'nearest' });
              }
            }} />
        </label>
        <div className="search-caption" role="status">
          {term ? options.length + (options.length === 1 ? ' match' : ' matches') : 'Jump to a page'}
        </div>
        <div id="workspace-matches" role="listbox" aria-label="Search results">
          {options.map(({ name, meta, icon: Icon, open }, i) => (
            <button key={meta + name} id={'match-' + i} role="option" aria-selected={i === active} tabIndex={-1}
              onMouseDown={e => e.preventDefault()} onClick={open}>
              <Icon size={17}/><b>{name}</b><small>{meta}</small><ArrowUpRight size={15} />
            </button>
          ))}
        </div>
        {!options.length && <p className="muted">Try a shorter name or the guest ID shown on the pass.</p>}
      </div>
    </Modal>
  );
}
