import { create } from "zustand";
import * as api from "../services/api";

type AuthState = {
  logged_in: boolean;
  unb: string;
  tracknick: string;
  nick: string;
  valid: boolean;
  cookie_path: string;
  error?: string;
};

type GuardState = {
  circuit_open: boolean;
  circuit_remaining_seconds: number;
  write_remaining: number;
  media_remaining: number;
  write_rpm: number;
  media_rpm: number;
};

type AppStore = {
  auth: AuthState | null;
  guard: GuardState | null;
  loading: boolean;
  refreshAuth: () => Promise<void>;
  refreshGuard: () => Promise<void>;
  refreshAll: () => Promise<void>;
};

export const useAppStore = create<AppStore>((set) => ({
  auth: null,
  guard: null,
  loading: false,
  refreshAuth: async () => {
    const res = await api.authStatus();
    if (res.ok && res.data) {
      set({ auth: res.data as AuthState });
    }
  },
  refreshGuard: async () => {
    const res = await api.guardStatus();
    if (res.ok && res.data) {
      set({ guard: res.data as GuardState });
    }
  },
  refreshAll: async () => {
    set({ loading: true });
    try {
      const [a, g] = await Promise.all([api.authStatus(), api.guardStatus()]);
      set({
        auth: a.ok ? (a.data as AuthState) : null,
        guard: g.ok ? (g.data as GuardState) : null,
      });
    } finally {
      set({ loading: false });
    }
  },
}));
