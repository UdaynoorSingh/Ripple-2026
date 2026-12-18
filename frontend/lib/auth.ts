import type { AuthenticationResultType } from '@aws-sdk/client-cognito-identity-provider';

export const apiBase = (process.env.NEXT_PUBLIC_API_URL || '').trim().replace(/\/+$/, '');
const region = (process.env.NEXT_PUBLIC_AWS_REGION || '').trim();
const pool = (process.env.NEXT_PUBLIC_USER_POOL_ID || '').trim();
const clientId = (process.env.NEXT_PUBLIC_CLIENT_ID || '').trim();

// Only a completely unconfigured build may use the same-origin, local demo API.
export const isCloud = Boolean(
  process.env.NEXT_PUBLIC_API_URL ||
  process.env.NEXT_PUBLIC_USER_POOL_ID ||
  process.env.NEXT_PUBLIC_CLIENT_ID ||
  process.env.NEXT_PUBLIC_AWS_REGION,
);
export const configError =
  isCloud &&
  !(
    /^https:\/\/[a-z0-9.-]+(:\d+)?$/i.test(apiBase) &&
    /^[a-z]{2}(-[a-z]+)+-\d+$/.test(region) &&
    pool.startsWith(region + '_') &&
    /^[a-z0-9]+$/i.test(pool.slice(region.length + 1)) &&
    /^[a-z0-9]+$/i.test(clientId)
  )
    ? 'The AWS setup is incomplete. Check the API address, region, user pool and app client before rebuilding.'
    : '';

type Session = { access: string; refresh: string; expires: number };
export type PasswordChallenge = { username: string; session: string };
const storageKey = `ripple.${pool}.${clientId}`;
const expired = 'Your session expired. Sign in again.';

function readSession(): Session | null {
  if (!isCloud || configError || typeof window === 'undefined') return null;
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
    if (
      typeof saved?.access === 'string' &&
      typeof saved.refresh === 'string' &&
      saved.access &&
      saved.refresh &&
      Number.isFinite(saved.expires)
    )
      return saved;
  } catch {
    // Disabled or damaged browser storage must not allow access.
  }
  return null;
}

function saveSession(result?: AuthenticationResultType, previousRefresh?: string) {
  const refresh = result?.RefreshToken || previousRefresh;
  if (!result?.AccessToken || !result.ExpiresIn || !refresh) throw new Error(expired);
  const value: Session = {
    access: result.AccessToken,
    refresh,
    expires: Date.now() + result.ExpiresIn * 1000,
  };
  try {
    sessionStorage.setItem(storageKey, JSON.stringify(value));
  } catch {
    throw new Error('Enable browser session storage to sign in.');
  }
  return value.access;
}

async function cognito() {
  if (configError || !isCloud) throw new Error(configError || 'Cognito is disabled in the local demo.');
  const {
    CognitoIdentityProviderClient,
    InitiateAuthCommand,
    RespondToAuthChallengeCommand,
    RevokeTokenCommand,
  } = await import('@aws-sdk/client-cognito-identity-provider');
  return {
    client: new CognitoIdentityProviderClient({ region }),
    InitiateAuthCommand,
    RespondToAuthChallengeCommand,
    RevokeTokenCommand,
  };
}

export async function signIn(username: string, password: string, challenge?: PasswordChallenge) {
  const { client, InitiateAuthCommand, RespondToAuthChallengeCommand } = await cognito();
  const result = challenge
    ? await client.send(
        new RespondToAuthChallengeCommand({
          ClientId: clientId,
          Session: challenge.session,
          ChallengeName: 'NEW_PASSWORD_REQUIRED',
          ChallengeResponses: { USERNAME: challenge.username, NEW_PASSWORD: password },
        }),
      )
    : await client.send(
        new InitiateAuthCommand({
          ClientId: clientId,
          AuthFlow: 'USER_PASSWORD_AUTH',
          AuthParameters: { USERNAME: username.trim(), PASSWORD: password },
        }),
      );

  if (result.ChallengeName === 'NEW_PASSWORD_REQUIRED' && result.Session) {
    return {
      session: result.Session,
      username: result.ChallengeParameters?.USER_ID_FOR_SRP || username.trim(),
    };
  }
  if (result.ChallengeName) throw new Error('Ask your administrator for help signing in.');
  saveSession(result.AuthenticationResult);
  return undefined;
}

export function signedIn(): boolean {
  return !isCloud || Boolean(readSession());
}

async function refreshAccess(session: Session) {
  const { client, InitiateAuthCommand } = await cognito();
  try {
    const result = await client.send(
      new InitiateAuthCommand({
        ClientId: clientId,
        AuthFlow: 'REFRESH_TOKEN_AUTH',
        AuthParameters: { REFRESH_TOKEN: session.refresh },
      }),
    );
    // A sign-out during the network request must remain effective.
    if (readSession()?.refresh !== session.refresh) throw new Error(expired);
    return saveSession(result.AuthenticationResult, session.refresh);
  } catch (error) {
    if (
      error instanceof Error &&
      (error.name === 'NotAuthorizedException' || error.message === expired)
    ) {
      if (readSession()?.refresh === session.refresh) sessionStorage.removeItem(storageKey);
      throw new Error(expired, { cause: error });
    }
    throw error;
  }
}

let refreshing: Promise<string> | undefined;

export async function getToken(): Promise<string> {
  if (!isCloud) return '';
  const session = readSession();
  if (!session) throw new Error(configError || expired);
  if (session.expires > Date.now() + 60_000) return session.access;
  refreshing ??= refreshAccess(session).finally(() => {
    refreshing = undefined;
  });
  return refreshing;
}

export function signOut(): void {
  const session = readSession();
  if (!session) return;
  sessionStorage.removeItem(storageKey);
  refreshing = undefined;
  // Revocation is best effort when the browser is offline.
  void cognito()
    .then(({ client, RevokeTokenCommand }) =>
      client.send(new RevokeTokenCommand({ ClientId: clientId, Token: session.refresh })),
    )
    .catch(() => {});
}
