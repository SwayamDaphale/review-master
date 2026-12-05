import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { STORAGE_KEYS, useStoredState } from '../lib/storage';
import { sessionFromCredential } from '../auth/google';
import { httpClient } from '../api/httpClient';
import { isRealApiMode } from '../api';
import type { Session } from './session';

const SESSION_DAYS = 7;

interface AuthContextValue {
  session: Session | null;
  isInitializing: boolean;
  signInWithGoogle: (credential: string) => { ok: true } | { ok: false; error: string };
  signInWithEmail: (email: string, password: string) => Promise<{ ok: true } | { ok: false; error: string }>;
  registerWithEmail: (
    email: string,
    password: string,
    displayName?: string,
  ) => Promise<{ ok: true } | { ok: false; error: string }>;
  signInDemo: () => void;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function isFresh(s: Session | null): s is Session {
  if (!s) return false;
  const age = Date.now() - Date.parse(s.signedInAt);
  return Number.isFinite(age) && age < SESSION_DAYS * 86_400_000;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [stored, setStored] = useStoredState<Session | null>(STORAGE_KEYS.session, null);
  const [isInitializing, setIsInitializing] = useState(isRealApiMode && !!stored?.accessToken);
  const session = isFresh(stored) ? stored : null;

  useEffect(() => {
    let active = true;
    async function restore() {
      if (!isRealApiMode) {
        setIsInitializing(false);
        return;
      }
      if (stored?.accessToken) {
        try {
          const me = await httpClient.getMe();
          if (active && me) {
            setStored((prev) =>
              prev
                ? {
                    ...prev,
                    roles: me.roles,
                    name: me.display_name || prev.name,
                  }
                : prev,
            );
          }
        } catch {
          // Token might be expired, attempt refresh
          try {
            const refreshed = await httpClient.refresh();
            if (active && refreshed) {
              setStored({
                provider: 'local',
                sub: refreshed.user.id,
                email: refreshed.user.email,
                name: refreshed.user.display_name || refreshed.user.email.split('@')[0],
                signedInAt: new Date().toISOString(),
                accessToken: refreshed.access_token,
                roles: refreshed.user.roles,
              });
            }
          } catch {
            if (active) {
              setStored(null);
            }
          }
        }
      }
      if (active) {
        setIsInitializing(false);
      }
    }
    restore();
    return () => {
      active = false;
    };
  }, []);

  const signInWithGoogle = useCallback(
    (credential: string) => {
      try {
        queryClient.clear();
        setStored(sessionFromCredential(credential));
        return { ok: true as const };
      } catch (e) {
        return { ok: false as const, error: e instanceof Error ? e.message : 'Sign-in failed.' };
      }
    },
    [queryClient, setStored],
  );

  const signInWithEmail = useCallback(
    async (email: string, password: string) => {
      try {
        const tokens = await httpClient.login(email, password);
        queryClient.clear();
        setStored({
          provider: 'local',
          sub: tokens.user.id,
          email: tokens.user.email,
          name: tokens.user.display_name || tokens.user.email.split('@')[0],
          signedInAt: new Date().toISOString(),
          accessToken: tokens.access_token,
          roles: tokens.user.roles,
        });
        return { ok: true as const };
      } catch (e) {
        return { ok: false as const, error: e instanceof Error ? e.message : 'Authentication failed.' };
      }
    },
    [queryClient, setStored],
  );

  const registerWithEmail = useCallback(
    async (email: string, password: string, displayName?: string) => {
      try {
        const tokens = await httpClient.register(email, password, displayName);
        queryClient.clear();
        setStored({
          provider: 'local',
          sub: tokens.user.id,
          email: tokens.user.email,
          name: tokens.user.display_name || tokens.user.email.split('@')[0],
          signedInAt: new Date().toISOString(),
          accessToken: tokens.access_token,
          roles: tokens.user.roles,
        });
        return { ok: true as const };
      } catch (e) {
        return { ok: false as const, error: e instanceof Error ? e.message : 'Registration failed.' };
      }
    },
    [queryClient, setStored],
  );

  const signInDemo = useCallback(() => {
    queryClient.clear();
    setStored({
      provider: 'demo',
      sub: 'demo-user',
      email: 'demo@reviewmaster.local',
      name: 'Demo user',
      signedInAt: new Date().toISOString(),
      roles: ['consumer'],
    });
  }, [queryClient, setStored]);

  const signOut = useCallback(() => {
    httpClient.logout().catch(() => {});
    window.google?.accounts?.id?.disableAutoSelect?.();
    queryClient.clear();
    setStored(null);
  }, [queryClient, setStored]);

  const value = useMemo(
    () => ({
      session,
      isInitializing,
      signInWithGoogle,
      signInWithEmail,
      registerWithEmail,
      signInDemo,
      signOut,
    }),
    [session, isInitializing, signInWithGoogle, signInWithEmail, registerWithEmail, signInDemo, signOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
