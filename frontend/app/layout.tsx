import type { Metadata } from 'next';
import '@fontsource-variable/dm-sans';
import '@fontsource-variable/newsreader';
import '@xyflow/react/dist/style.css';
import './globals.css';
import './council.css';
import './workspace.css';
import './schedule.css';

export const metadata: Metadata = {
  title: 'Ripple · Event workspace',
  description:
    'Explore the impact of an event change, validate recovery plans and coordinate your team.',
  referrer: 'no-referrer',
  icons: { icon: '/ripple.svg' },
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
