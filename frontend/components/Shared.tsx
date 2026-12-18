import { useEffect, useRef } from 'react';
import {
  X,
  CheckCircle2,
  CircleX,
  Armchair,
  Utensils,
  Flower2,
  BusFront,
  Users,
  Accessibility,
  CookingPot,
  Zap,
  Lightbulb,
  Camera,
  SquareParking,
  Navigation,
  Landmark,
  Boxes,
  type LucideIcon,
} from 'lucide-react';
import { labels } from '../lib/api';
import type { Check, ResponseStatus, Arrangement } from '../lib/types';

export function Brand() {
  return (
    <span className="brand">
      <img src="/ripple.svg" width="39" height="39" alt="" />
      Ripple
    </span>
  );
}
export function Badge({ status }: { status: ResponseStatus | Arrangement['status'] }) {
  return (
    <span className={'badge ' + status}>
      <i className="dot" />
      {labels[status]}
    </span>
  );
}
export const nodeIcons: Record<string, LucideIcon> = {
  venue: Landmark,
  seating: Armchair,
  catering: Utensils,
  decor: Flower2,
  transport: BusFront,
  guests: Users,
  access: Accessibility,
  counters: CookingPot,
  power: Zap,
  lighting: Lightbulb,
  photo: Camera,
  parking: SquareParking,
  directions: Navigation,
};
export function Tile({ id }: { id: string }) {
  const Icon = Object.hasOwn(nodeIcons, id) ? nodeIcons[id] : Boxes;
  return (
    <span className={'tile t-' + id}>
      <Icon size={18} />
    </span>
  );
}
export function Avatar({ name }: { name: string }) {
  return (
    <span className={'avatar color' + (name.charCodeAt(0) % 5)}>
      {name
        .split(' ')
        .map((w) => w[0])
        .slice(0, 2)
        .join('')}
    </span>
  );
}
export function Checks({ checks }: { checks: Check[] }) {
  return (
    <div className="checks">
      {checks.map((c) => (
        <div key={c.name} className={c.passed ? 'pass' : 'fail'}>
          {c.passed ? <CheckCircle2 /> : <CircleX />}
          <div>
            <b>{c.name}</b>
            <p>{c.detail}</p>
          </div>
        </div>
      ))}
    </div>
  );
}
export function Modal({
  title,
  children,
  close,
  wide = false,
  drawer = false,
}: {
  title: string;
  children: React.ReactNode;
  close: () => void;
  wide?: boolean;
  drawer?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    el.showModal();
    return () => {
      el.close();
      document.body.style.overflow = overflow;
    };
  }, []);
  return (
    <dialog
      ref={ref}
        className={'modal ' + (drawer ? 'drawer' : wide ? 'wide' : '')}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div>
        <div className="panel-title">
          <h2>{title}</h2>
          <button className="icon-btn" aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        <div className="modal-content">{children}</div>
      </div>
    </dialog>
  );
}
