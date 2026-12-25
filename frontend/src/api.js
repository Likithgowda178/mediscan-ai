// Thin fetch wrapper around the FastAPI backend. /api is proxied by Vite on a laptop, and routed by Vercel online.
const TOKEN_KEY = "mediscan_token";

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));

function errorMessage(detail, status) {
  if (typeof detail === "string") return detail;
  if (detail?.message) return detail.message;
  if (Array.isArray(detail)) return detail.map((d) => `${(d.loc || []).at(-1)}: ${d.msg}`).join("; ");
  if (status === 504) return "This took too long and was stopped. Please try again, or use a smaller file.";
  return `Something went wrong on the server (error ${status}). Please try again.`;
}

async function request(path, { method = "GET", json, body, as = "json" } = {}) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (json) headers["Content-Type"] = "application/json";
  if (body instanceof Blob) headers["Content-Type"] = "application/octet-stream";
  let res;
  try {
    res = await fetch(`/api${path}`, { method, headers, body: json ? JSON.stringify(json) : body });
  } catch {
    throw new Error(import.meta.env.DEV ? "Cannot reach the MediScan backend. Is it running on port 8000?"
      : "Cannot reach MediScan. Check your internet connection and try again.");
  }
  if (res.status === 401 && token) {
    setToken(null);
    window.dispatchEvent(new Event("mediscan:logout"));
  }
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;   // a crash page is not JSON
    throw new Error(errorMessage(detail, res.status));
  }
  if (as === "response") return res;
  return res.status === 204 ? null : res[as]();
}

// Vercel accepts at most 4.5 MB per request, so larger uploads are sent in parts and joined by the backend.
const PART_BYTES = 4 * 1024 * 1024;
export const MAX_UPLOAD_BYTES = 30 * PART_BYTES;

async function sendInParts(files, onProgress) {
  const stream = new Blob(files);
  const total = Math.ceil(stream.size / PART_BYTES);
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
  let next = 0;
  let done = 0;
  async function sender() {
    while (next < total) {
      const n = next++;
      await request(`/uploads/${id}/${n}`, { method: "PUT", body: stream.slice(n * PART_BYTES, (n + 1) * PART_BYTES) });
      onProgress(++done / total);
    }
  }
  await Promise.all([sender(), sender(), sender()]);
  return id;
}

async function analyze(fields, files, onProgress) {
  const form = new FormData();
  Object.entries(fields).forEach(([k, v]) => v && form.append(k, v));
  if (files.reduce((sum, f) => sum + f.size, 0) > PART_BYTES) {
    onProgress(0);
    form.append("upload_id", await sendInParts(files, onProgress));
    form.append("sent_files", JSON.stringify(files.map((f) => ({ name: f.name, size: f.size }))));
  } else {
    files.forEach((f) => form.append("files", f));
  }
  onProgress(1);
  return request("/analyses", { method: "POST", body: form });
}

export const api = {
  register: (name, email, password) => request("/auth/register", { method: "POST", json: { name, email, password } }),
  login: (email, password) => request("/auth/login", { method: "POST", json: { email, password } }),
  me: () => request("/auth/me"),
  meta: () => request("/meta/categories"),
  health: () => request("/health"),
  rfMetrics: () => request("/ml/rf/metrics"),
  analyze,
  list: () => request("/analyses"),
  get: (id) => request(`/analyses/${id}`),
  remove: (id) => request(`/analyses/${id}`, { method: "DELETE" }),
  exportPdf: (id) => request(`/analyses/${id}/export.pdf`, { as: "blob" }),
  // A page of the report, and how wide it is in the pixels that the stored positions use.
  evidence: async (id, page) => {
    const res = await request(`/analyses/${id}/evidence/${page}`, { as: "response" });
    return { blob: await res.blob(), width: Number(res.headers.get("X-Page-Width")) };
  },
  highlight: (id) => request(`/analyses/${id}/highlight.png`, { as: "blob" }),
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
