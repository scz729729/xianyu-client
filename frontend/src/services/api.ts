import axios, { AxiosError } from "axios";

export function isTauri(): boolean {
  const w = window as unknown as Record<string, unknown>;
  return (
    "__TAURI_INTERNALS__" in w ||
    "__TAURI__" in w ||
    location.protocol === "tauri:" ||
    location.hostname === "tauri.localhost"
  );
}

// In the packaged app the page is served from tauri://localhost, so a relative
// "/api" would hit the asset server (returns index.html), not the sidecar.
export const API_BASE: string =
  import.meta.env.VITE_API_BASE || (isTauri() ? "http://127.0.0.1:8000" : "");

const api = axios.create({ baseURL: API_BASE, timeout: 120000 });

// Guard against non-JSON 200 responses (e.g. HTML fallback) silently becoming "失败".
api.interceptors.response.use((resp) => {
  if (typeof resp.data === "string" && resp.config.responseType !== "text") {
    throw new Error(
      `后端返回了非 JSON 响应（${resp.config.url}，API_BASE=${API_BASE || "相对路径"}），可能未连到 sidecar：${resp.data.slice(0, 200)}`,
    );
  }
  return resp;
});

export type ApiResult<T = unknown> = {
  ok: boolean;
  data?: T;
  error?: string;
  error_type?: string;
  hint?: string;
  retry_after?: number;
};

export function getErrorMessage(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const ax = err as AxiosError<ApiResult>;
    const body = ax.response?.data as (ApiResult & { detail?: unknown }) | undefined;
    const status = ax.response?.status ? `HTTP ${ax.response.status}` : "";
    if (body && typeof body === "object") {
      if (body.error) {
        return [body.error, body.hint, body.error_type && `(${body.error_type})`]
          .filter(Boolean)
          .join(" — ");
      }
      if (body.detail)
        return typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    }
    if (ax.code === "ECONNABORTED") return `请求超时：${ax.message}`;
    if (!ax.response) return `无法连接后端 ${API_BASE || ""}：${ax.message}`;
    return [status, ax.message].filter(Boolean).join(" ") || "网络错误";
  }
  if (err instanceof Error) return err.message;
  return String(err);
}

export async function health() {
  const { data } = await api.get<ApiResult>("/api/health");
  return data;
}

export async function authStatus() {
  const { data } = await api.get<ApiResult>("/api/auth/status");
  return data;
}

export async function loginWithCookie(cookie: string) {
  const { data } = await api.post<ApiResult>("/api/auth/login", { cookie });
  return data;
}

export async function loginWithCookieJson(cookie_json: string) {
  const { data } = await api.post<ApiResult>("/api/auth/login", { cookie_json });
  return data;
}

export async function loginUpload(file: File) {
  const form = new FormData();
  form.append("cookie_file", file);
  const { data } = await api.post<ApiResult>("/api/auth/login/upload", form);
  return data;
}

export async function loginFromBrowser(browser = "auto") {
  const { data } = await api.post<ApiResult>("/api/auth/login", {
    from_browser: true,
    browser,
  });
  return data;
}

export type QrTask = {
  task_id: string;
  status: "pending" | "success" | "failed";
  stage?: string;
  error?: string | null;
  result?: unknown;
  timeout?: number;
};

export async function startQrLogin(timeout = 180) {
  const { data } = await api.post<ApiResult<QrTask>>("/api/auth/login/qr", { timeout });
  return data;
}

export async function getQrLogin(taskId: string) {
  const { data } = await api.get<ApiResult<QrTask>>(`/api/auth/login/qr/${taskId}`);
  return data;
}

export async function getRuntimeLog(lines = 500) {
  const { data } = await api.get<ApiResult<{ path: string; dir: string; content: string }>>(
    "/api/logs/runtime",
    { params: { lines } },
  );
  return data;
}

export async function openPath(path: string): Promise<boolean> {
  if (!isTauri()) return false;
  const w = window as unknown as {
    __TAURI_INTERNALS__?: { invoke: (cmd: string, args?: unknown) => Promise<unknown> };
  };
  if (!w.__TAURI_INTERNALS__) return false;
  await w.__TAURI_INTERNALS__.invoke("open_path", { path });
  return true;
}

export async function resetGuard() {
  const { data } = await api.post<ApiResult>("/api/auth/reset-guard");
  return data;
}

export async function listItems(limit = 50) {
  const { data } = await api.get<ApiResult>("/api/items", { params: { limit } });
  return data;
}

export async function publishItem(payload: {
  title: string;
  desc: string;
  price: number;
  images?: string[];
  images_json?: string;
  delivery?: string;
}) {
  const { data } = await api.post<ApiResult>("/api/items/publish", payload);
  return data;
}

export async function deleteItem(itemId: string) {
  const { data } = await api.delete<ApiResult>(`/api/items/${itemId}`);
  return data;
}

export async function uploadMedia(file: File) {
  const form = new FormData();
  form.append("file", file);
  const { data } = await api.post<ApiResult>("/api/media/upload", form);
  return data;
}

export async function guardStatus() {
  const { data } = await api.get<ApiResult>("/api/guard/status");
  return data;
}

export async function getLogs(page = 1, pageSize = 50) {
  const { data } = await api.get<ApiResult>("/api/logs", {
    params: { page, page_size: pageSize },
  });
  return data;
}

export default api;

export type SearchItem = {
  item_id: string;
  title: string;
  price: string;
  price_value?: number | null;
  original_price?: string | null;
  image_url?: string;
  seller_nick?: string;
  location?: string;
  condition?: string | null;
  badge?: string | null;
  publish_time?: string | null;
  url: string;
};

export type SearchResult = {
  items: SearchItem[];
  total: number;
  total_raw: number;
  pages_fetched?: number;
  pages_total?: number | null;
  result_kind?: string;
  keyword: string;
};

export type SearchTask = {
  task_id: string;
  status: "pending" | "success" | "failed";
  stage?: string;
  error?: string | null;
  warning?: string | null;
  result?: SearchResult | null;
};

export async function startSearch(body: {
  keyword: string; pages: number; price_min: number | null; price_max: number | null;
  exclude: string[]; sort: string; headless: boolean;
}) {
  const { data } = await api.post<ApiResult<SearchTask>>("/api/search", body, { validateStatus: () => true });
  return data;
}

export async function getSearch(id: string) {
  const { data } = await api.get<ApiResult<SearchTask>>(`/api/search/${id}`);
  return data;
}

// ---------------------------------------------------------------- messages (read-only)
export type Chat = {
  cid: string;
  peer_nick: string;
  peer_user_id: string;
  avatar: string;
  item_id: string;
  item_title: string;
  item_image: string;
  last_msg: string;
  last_ts: number | null;
  unread: number;
  session_type: number;
};

export type ChatMessage = {
  message_id: string;
  sender: "me" | "peer";
  sender_id: string;
  sender_name: string;
  time: number | null;
  type: "text" | "image" | "card" | "system";
  text: string;
  images: string[];
};

export type WatchStatus = {
  state: "stopped" | "connecting" | "connected" | "backoff" | "error";
  running: boolean;
  error: string | null;
  seq: number;
  reconnects: number;
};

export type ImEvent = {
  seq: number;
  event: "message" | "new_msg";
  cid: string;
  text?: string;
  send_user_name?: string;
  send_user_id?: string;
  is_me?: boolean;
  received_at: number;
};

const anyStatus = { validateStatus: () => true };

export async function listChats(limit = 50) {
  const { data } = await api.get<ApiResult<{ chats: Chat[]; has_more: boolean; note?: string }>>(
    "/api/messages/chats", { params: { limit }, ...anyStatus });
  return data;
}

export async function chatHistory(cid: string, before?: string | null, limit = 30) {
  const { data } = await api.get<ApiResult<{ messages: ChatMessage[]; has_more: boolean; next_before: string | null }>>(
    `/api/messages/chats/${encodeURIComponent(cid)}/history`, { params: { limit, before: before || undefined }, ...anyStatus });
  return data;
}

export async function watchStart() {
  const { data } = await api.post<ApiResult<WatchStatus>>("/api/messages/watch/start", null, anyStatus);
  return data;
}

export async function watchStop() {
  const { data } = await api.post<ApiResult<WatchStatus>>("/api/messages/watch/stop", null, anyStatus);
  return data;
}

export async function imEvents(after: number) {
  const { data } = await api.get<ApiResult<{ events: ImEvent[]; seq: number; status: WatchStatus }>>(
    "/api/messages/events", { params: { after }, timeout: 15000 });
  return data;
}

type TauriInternals = { invoke: (cmd: string, args?: unknown) => Promise<unknown> };

export async function notify(title: string, body: string): Promise<void> {
  const w = window as unknown as { __TAURI_INTERNALS__?: TauriInternals };
  const t = w.__TAURI_INTERNALS__;
  try {
    if (t) {
      let granted = (await t.invoke("plugin:notification|is_permission_granted")) as boolean | null;
      if (!granted) granted = (await t.invoke("plugin:notification|request_permission")) === "granted";
      if (granted) await t.invoke("plugin:notification|notify", { options: { title, body } });
      return;
    }
    if ("Notification" in window) {
      if (Notification.permission === "default") await Notification.requestPermission();
      if (Notification.permission === "granted") new Notification(title, { body });
    }
  } catch {
    /* notifications are best-effort */
  }
}
