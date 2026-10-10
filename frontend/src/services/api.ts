import axios, { AxiosError } from "axios";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE || "",
  timeout: 120000,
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
    const body = ax.response?.data;
    const parts = [body?.error, body?.hint].filter(Boolean);
    if (parts.length) return parts.join(" — ");
    return ax.message || "网络错误";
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

export async function loginQr(timeout?: number) {
  const { data } = await api.post<ApiResult>("/api/auth/login/qr", { timeout });
  return data;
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
