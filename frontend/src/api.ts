export type Client = { id: string; name: string; phone?: string | null };
export type ReportPhoto = { id: string; caption: string | null };
export type Pair = {
  pair_index: number;
  before: ReportPhoto | null;
  after: ReportPhoto | null;
  complete: boolean;
};
export type Report = {
  id: string;
  client_id: string;
  title: string;
  description: string;
  location_label: string | null;
  status: "draft" | "completed";
  created_at: string;
  pairs: Pair[];
};
export type AdminUser = {
  id: string;
  email: string;
  is_approved: boolean;
  client_count: number;
  report_count: number;
};
export type AdminClient = {
  id: string;
  user_id: string;
  user_email: string;
  name: string;
  phone: string | null;
  report_count: number;
};
export type AdminReport = {
  id: string;
  user_id: string;
  user_email: string;
  client_id: string;
  client_name: string;
  client_phone: string | null;
  title: string;
  description: string;
  status: "draft" | "completed";
  created_at: string;
  completed_at: string | null;
  photo_count: number;
};
export type AdminOverview = {
  stats: { users: number; pending_users: number; clients: number; reports: number; drafts: number; completed: number };
  users: AdminUser[];
  clients: AdminClient[];
  reports: AdminReport[];
  total_reports: number;
  page: number;
  page_size: number;
};
export type AdminFilters = { user_id?: string; client_id?: string; page?: number; page_size?: number };

const tokenKey = "verde.access-token";
const apiBase = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");
export const getToken = () => localStorage.getItem(tokenKey);

let unauthorizedHandler: ((message: string) => void) | null = null;
export function setUnauthorizedHandler(handler: ((message: string) => void) | null) {
  unauthorizedHandler = handler;
}

async function extractErrorMessage(response: Response, fallback: string): Promise<string> {
  const body = await response.json().catch(() => null);
  const detail = body?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (typeof item?.msg === "string" ? item.msg : ""))
      .filter(Boolean);
    if (messages.length > 0) return messages.join(" ");
  }
  return fallback;
}

async function authorizedFetch(
  path: string,
  init: RequestInit = {},
  fallbackError = "Não foi possível concluir a solicitação.",
): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(`${apiBase}/api${path}`, { ...init, headers });
  } catch {
    throw new Error("Não foi possível conectar ao servidor. Verifique sua conexão e tente novamente.");
  }
  if (!response.ok) {
    const message = await extractErrorMessage(response, fallbackError);
    if (response.status === 401 && path !== "/auth/login") {
      localStorage.removeItem(tokenKey);
      unauthorizedHandler?.(message);
    }
    throw new Error(message);
  }
  return response;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authorizedFetch(path, init);
  return response.status === 204 ? (undefined as T) : response.json();
}

export const api = {
  currentUser: () => request<{ id: string; email: string; is_admin: boolean }>("/auth/me"),
  async login(email: string, password: string) {
    const data = await request<{ access_token: string }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    localStorage.setItem(tokenKey, data.access_token);
  },
  register(email: string, password: string) {
    return request<{ message: string }>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
  },
  forgot: (email: string) =>
    request<{ message: string }>("/auth/forgot", { method: "POST", body: JSON.stringify({ email }) }),
  reset: (token: string, password: string) =>
    request<{ message: string }>("/auth/reset", {
      method: "POST",
      body: JSON.stringify({ token, password }),
    }),
  clients: () => request<Client[]>("/clients"),
  createClient: (name: string, phone: string) =>
    request<Client>("/clients", { method: "POST", body: JSON.stringify({ name, phone: phone || null }) }),
  reports: () => request<Report[]>("/reports"),
  createReport: (client_id: string, title: string, description: string, location_label: string) =>
    request<Report>("/reports", {
      method: "POST",
      body: JSON.stringify({ client_id, title, description, location_label: location_label || null }),
    }),
  report: (id: string) => request<Report>(`/reports/${id}`),
  reopenReport: (id: string) =>
    request<Report>(`/reports/${id}/reopen`, { method: "POST" }),
  updateReport: (
    id: string,
    title: string,
    description: string,
    location_label: string,
    photos: Array<{ id: string; caption: string | null }>,
  ) =>
    request<Report>(`/reports/${id}`, {
      method: "PATCH",
      body: JSON.stringify({
        title,
        description,
        location_label: location_label || null,
        photos,
      }),
    }),
  adminOverview: (filters: AdminFilters = {}) => {
    const query = new URLSearchParams();
    Object.entries(filters).forEach(([key, value]) => {
      if (value !== undefined && value !== "") query.set(key, String(value));
    });
    return request<AdminOverview>(`/admin/overview?${query.toString()}`);
  },
  approveAdminUser: (userId: string) =>
    request<{ id: string; email: string; is_approved: boolean }>(
      `/admin/users/${userId}/approve`,
      { method: "POST" },
    ),
  async exportAdminReports(filters: AdminFilters = {}) {
    const query = new URLSearchParams();
    if (filters.user_id) query.set("user_id", filters.user_id);
    if (filters.client_id) query.set("client_id", filters.client_id);
    const response = await authorizedFetch(
      `/admin/reports.csv?${query.toString()}`,
      {},
      "Não foi possível exportar os relatórios.",
    );
    return response.blob();
  },
  async photo(reportId: string, photoId: string) {
    const response = await authorizedFetch(
      `/reports/${reportId}/photos/${photoId}`,
      {},
      "Não foi possível carregar uma foto deste relatório.",
    );
    return response.blob();
  },
  deletePhoto: (reportId: string, photoId: string) =>
    request<void>(`/reports/${reportId}/photos/${photoId}`, { method: "DELETE" }),
  upload: async (
    id: string,
    pair_index: number,
    stage: "before" | "after",
    file: File,
    caption: string,
    replaceExisting = false,
  ) => {
    const form = new FormData();
    form.append("pair_index", String(pair_index));
    form.append("stage", stage);
    form.append("file", file);
    form.append("caption", caption);
    form.append("replace_existing", String(replaceExisting));
    await request(`/reports/${id}/photos`, { method: "POST", body: form });
  },
  async pdf(id: string) {
    const response = await authorizedFetch(
      `/reports/${id}/pdf`,
      { method: "POST" },
      "Não foi possível gerar o PDF.",
    );
    return response.blob();
  },
  logout: () => localStorage.removeItem(tokenKey),
};
