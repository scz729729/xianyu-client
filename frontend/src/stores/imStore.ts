import { create } from "zustand";
import * as api from "../services/api";

// One global poller for watcher events (bounded): runs while the app is open,
// so notifications work on any page. Sequential setTimeout chain, backoff on errors.
type ImStore = {
  status: api.WatchStatus | null;
  events: api.ImEvent[];
  seq: number;
  notifyEnabled: boolean;
  setNotify: (v: boolean) => void;
  setStatus: (s: api.WatchStatus | null) => void;
};

const MAX_EVENTS = 500;

export const useImStore = create<ImStore>((set) => ({
  status: null,
  events: [],
  seq: 0,
  notifyEnabled: localStorage.getItem("im.notify") !== "0",
  setNotify: (v) => {
    localStorage.setItem("im.notify", v ? "1" : "0");
    set({ notifyEnabled: v });
  },
  setStatus: (s) => set({ status: s }),
}));

let timer: number | null = null;
let running = false;
// First successful poll only establishes the baseline (don't notify history);
// afterwards every new message notifies, including the very first one (seq 0 -> 1).
let primed = false;

export function startImPolling() {
  if (running) return;
  running = true;
  const tick = async (failures: number) => {
    if (!running) return;
    let next = 3000;
    try {
      const { seq, status: prev } = useImStore.getState();
      const r = await api.imEvents(seq);
      if (r.ok && r.data) {
        const st = useImStore.getState();
        const fresh = r.data.events.filter((e) => e.seq > st.seq);
        // backend restarted -> seq went backwards
        const reset = r.data.seq < st.seq;
        useImStore.setState({
          status: r.data.status,
          seq: r.data.seq,
          events: reset ? r.data.events.slice(-MAX_EVENTS) : [...st.events, ...fresh].slice(-MAX_EVENTS),
        });
        if (st.notifyEnabled && primed && !reset) {
          for (const e of fresh.filter((x) => x.event === "message" && !x.is_me).slice(-3)) {
            void api.notify(`闲鱼消息 · ${e.send_user_name || "新消息"}`, e.text || "[新消息]");
          }
        }
        primed = true;
        next = r.data.status.running ? 2000 : 5000;
        void prev;
      }
      failures = 0;
    } catch {
      failures += 1;
      next = Math.min(3000 * 2 ** failures, 60000);
    }
    if (running) timer = window.setTimeout(() => void tick(failures), next);
  };
  void tick(0);
}

export function stopImPolling() {
  running = false;
  if (timer) window.clearTimeout(timer);
  timer = null;
}
