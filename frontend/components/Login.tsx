'use client';

import { useState, type FormEvent } from 'react';
import { ArrowRight } from 'lucide-react';
import { configError, signIn, type PasswordChallenge } from '../lib/auth';
import { Brand } from './Shared';

function explain(error: unknown, changing: boolean) {
  if (!(error instanceof Error)) return 'Sign-in failed. Try again.';
  switch (error.name) {
    case 'UserNotFoundException':
    case 'NotAuthorizedException':
      return changing
        ? 'Your invitation session expired. Start again.'
        : 'Check your username and password.';
    case 'InvalidPasswordException':
      return 'Choose a different password that meets all the requirements.';
    case 'TooManyRequestsException':
    case 'LimitExceededException':
      return 'Too many attempts. Wait a few minutes before trying again.';
    case 'PasswordResetRequiredException':
      return 'Ask your administrator for a new temporary password.';
    default:
      return error.name === 'Error'
        ? error.message
        : 'Unable to sign in. Check your connection and try again.';
  }
}

export default function Login({ onSuccess }: { onSuccess: () => void }) {
  const [challenge, setChallenge] = useState<PasswordChallenge>();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (configError || pending) return;
    setPending(true);
    setError('');
    try {
      const next = await signIn(username, password, challenge);
      setPassword('');
      if (next) setChallenge(next);
      else onSuccess();
    } catch (err) {
      setError(explain(err, Boolean(challenge)));
    } finally {
      setPending(false);
    }
  }

  return (
    <main style={{ display: 'grid', placeItems: 'center', minHeight: '100dvh', padding: 20 }}>
      <form
        className="card stack"
        onSubmit={submit}
        style={{ width: 'min(100%, 420px)', padding: 'clamp(22px, 5vw, 38px)', gap: 20 }}
      >
        <Brand />
        <div className="stack" style={{ gap: 7 }}>
          <h1 style={{ fontSize: '1.65rem' }}>
            {challenge ? 'Create a password' : 'Organiser sign in'}
          </h1>
          <p className="muted">
            {challenge
              ? 'Use at least 12 characters with uppercase and lowercase letters, a number and a symbol.'
              : 'Use the organiser account from your invitation to access your event.'}
          </p>
        </div>
        <label className="field">
          Username
          <input
            required
            name="username"
            autoComplete="username"
            autoCapitalize="none"
            value={username}
            readOnly={Boolean(challenge)}
            onChange={(e) => setUsername(e.target.value)}
          />
        </label>
        <label className="field">
          {challenge ? 'New password' : 'Password'}
          <input
            key={challenge ? 'new' : 'current'}
            required
            name="password"
            type="password"
            minLength={challenge ? 12 : 1}
            maxLength={256}
            autoFocus={Boolean(challenge)}
            autoComplete={challenge ? 'new-password' : 'current-password'}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {(configError || error) && (
          <p className="error" role="alert">
            {configError || error}
          </p>
        )}
        <button type="submit" disabled={pending || Boolean(configError)} className="btn primary">
          {pending ? 'Signing in…' : challenge ? 'Save password and sign in' : 'Sign in'}
          <ArrowRight size={17} />
        </button>
        {challenge && (
          <button
            type="button"
            className="btn"
            disabled={pending}
            onClick={() => {
              setChallenge(undefined);
              setPassword('');
              setError('');
            }}
          >
            Start again
          </button>
        )}
      </form>
    </main>
  );
}
