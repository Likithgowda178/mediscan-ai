// Thin fetch wrapper around the FastAPI backend (proxied at /api by Vite).
const TOKEN_KEY = "mediscan_token";

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));

function errorMessage(detail, status) {
  if (!detail) return `Request failed (${status})`;
  if (typeof detail === "string") return detail;
  if (detail.message) return detail.message;
  if (Array.isArray(detail)) return detail.map((d) => `${(d.loc || []).slice(-1)[0]}: ${d.msg}`).join("; ");
  return JSON.stringify(detail);
}

async function request(path, { method = "GET", json, form, blob = false } = {}) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form) {
    body = form;
  }
  let res;
  try {
    res = await fetch(`/api${path}`, { method, headers, body });
  } catch {
    throw new Error("Cannot reach the MediScan backend. Is it running on port 8000?");
  }
  if (res.status === 401 && token) {
    setToken(null);
    window.dispatchEvent(new Event("mediscan:logout"));
  }
  if (!res.ok) {
    let detail;
    try {
      detail = (await res.json()).detail;
    } catch {
      /* non-JSON error */
    }
    const err = new Error(errorMessage(detail, res.status));
    err.code = detail?.code;
    err.status = res.status;
    throw err;
  }
  if (res.status === 204) return null;
  return blob ? res.blob() : res.json();
}

export const api = {
  register: (name, email, password) => request("/auth/register", { method: "POST", json: { name, email, password } }),
  login: (email, password) => request("/auth/login", { method: "POST", json: { email, password } }),
  me: () => request("/auth/me"),
  meta: () => request("/meta/categories"),
  health: () => request("/health"),
  rfMetrics: () => request("/ml/rf/metrics"),
  analyze: (form) => request("/analyses", { method: "POST", form }),
  list: () => request("/analyses"),
  get: (id) => request(`/analyses/${id}`),
  remove: (id) => request(`/analyses/${id}`, { method: "DELETE" }),
  exportPdf: (id) => request(`/analyses/${id}/export.pdf`, { blob: true }),
  evidence: (id, page) => request(`/analyses/${id}/evidence/${page}`, { blob: true }),
  highlight: (id) => request(`/analyses/${id}/highlight.png`, { blob: true }),
  trendMarkers: () => request("/trends/markers"),
  trend: (key) => request(`/trends/${key}`),
};

export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
