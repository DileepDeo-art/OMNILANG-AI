import { clearAuthSession, getAuthToken } from "../utils/auth";

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

const DEFAULT_TIMEOUT_MS = 25000;

export class ApiError extends Error {
  constructor(message, { status = 0, data = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

function parseErrorDetail(data, status) {
  if (!data) {
    return `Request failed with status ${status}.`;
  }
  if (typeof data.detail === "string") {
    return data.detail;
  }
  if (data.detail && typeof data.detail === "object" && typeof data.detail.message === "string") {
    return data.detail.message;
  }
  if (Array.isArray(data.detail) && data.detail.length > 0) {
    return data.detail
      .map((item) => item?.msg || JSON.stringify(item))
      .join(", ");
  }
  if (typeof data.message === "string") {
    return data.message;
  }
  return `Request failed with status ${status}.`;
}

async function request(
  path,
  {
    method = "GET",
    body,
    headers = {},
    auth = true,
    signal,
    timeoutMs = DEFAULT_TIMEOUT_MS,
  } = {}
) {
  const requestHeaders = { ...headers };
  const isFormData =
    typeof FormData !== "undefined" && body instanceof FormData;

  if (!isFormData && body !== undefined && !requestHeaders["Content-Type"]) {
    requestHeaders["Content-Type"] = "application/json";
  }

  if (auth) {
    const token = getAuthToken();
    if (token) {
      requestHeaders.Authorization = `Bearer ${token}`;
    }
  }

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      clearTimeout(timeoutId);
      throw new DOMException("Aborted", "AbortError");
    }
    signal.addEventListener("abort", onExternalAbort, { once: true });
  }

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers: requestHeaders,
      body: isFormData
        ? body
        : body !== undefined
          ? JSON.stringify(body)
          : undefined,
      signal: controller.signal,
    });

    const contentType = response.headers.get("content-type") || "";
    const data = contentType.includes("application/json")
      ? await response.json().catch(() => null)
      : null;

    if (!response.ok) {
      if (response.status === 401 && auth) {
        clearAuthSession();
        window.dispatchEvent(new CustomEvent("omnilang:unauthorized"));
      }
      throw new ApiError(parseErrorDetail(data, response.status), {
        status: response.status,
        data,
      });
    }

    return data;
  } catch (error) {
    if (error?.name === "AbortError") {
      if (signal?.aborted) {
        throw error;
      }
      throw new ApiError("Request timed out. Please try again.", {
        status: 408,
      });
    }
    if (error instanceof ApiError) {
      throw error;
    }
    console.error("OMNILANG API connection error:", {
  url: `${API_BASE_URL}${path}`,
  error: error,
  message: error?.message,
  name: error?.name,
});

throw new ApiError(
  `Backend connection failed: ${error?.message || "Unknown network error"}`,
  { status: 0 }
);
  } finally {
    clearTimeout(timeoutId);
    signal?.removeEventListener("abort", onExternalAbort);
  }
}

export const systemApi = {
  health: (signal) => request("/api/health", { auth: false, signal }),
};

export const authApi = {
  register: (payload) =>
    request("/api/auth/register", { method: "POST", body: payload, auth: false }),
  login: (payload) =>
    request("/api/auth/login", { method: "POST", body: payload, auth: false }),
  logout: () => request("/api/auth/logout", { method: "POST" }),
  me: (signal) => request("/api/auth/me", { signal }),
};

export const userApi = {
  getProfile: (signal) => request("/api/user/profile", { signal }),
  updateProfile: (payload) =>
    request("/api/user/profile", { method: "PATCH", body: payload }),
};

export const languagesApi = {
  list: (includeAuto = true, signal) =>
    request(`/api/languages?include_auto=${includeAuto}`, {
      auth: false,
      signal,
    }),
  models: (signal) =>
    request("/api/languages/models", {
      auth: false,
      signal,
    }),
};

export const documentsApi = {
  extract: (file, signal) => {
    const formData = new FormData();
    formData.append("file", file);
    return request("/api/documents/extract", {
      method: "POST",
      body: formData,
      signal,
      timeoutMs: 45000,
    });
  },
  translate: (
    file,
    { sourceLanguage = "auto", targetLanguage = "Hindi", saveToHistory = true } = {},
    signal
  ) => {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("source_language", sourceLanguage);
    formData.append("target_language", targetLanguage);
    formData.append("save_to_history", String(saveToHistory));
    return request("/api/documents/translate", {
      method: "POST",
      body: formData,
      signal,
      timeoutMs: 60000,
    });
  },
};

export const translationApi = {
  translate: (payload, signal) =>
    request("/api/translate", { method: "POST", body: payload, signal }),
};

export const historyApi = {
  list: ({ search = "", limit = 25, offset = 0 } = {}, signal) => {
    const params = new URLSearchParams({
      limit: String(limit),
      offset: String(offset),
    });
    if (search.trim()) {
      params.set("search", search.trim());
    }
    return request(`/api/history?${params.toString()}`, { signal });
  },
  create: (payload) =>
    request("/api/history", { method: "POST", body: payload }),
  remove: (id) => request(`/api/history/${id}`, { method: "DELETE" }),
  clear: () => request("/api/history", { method: "DELETE" }),
};

export const glossaryApi = {
  list: ({ search = "", language = "" } = {}, signal) => {
    const params = new URLSearchParams();
    if (search.trim()) params.set("search", search.trim());
    if (language.trim()) params.set("language", language.trim());
    const qs = params.toString();
    return request(`/api/glossary${qs ? `?${qs}` : ""}`, { signal });
  },
  create: (payload) =>
    request("/api/glossary", { method: "POST", body: payload }),
  update: (id, payload) =>
    request(`/api/glossary/${id}`, { method: "PATCH", body: payload }),
  remove: (id) => request(`/api/glossary/${id}`, { method: "DELETE" }),
};

export const ocrApi = {
  extract: (file, language = "English", signal) => {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("language", language);
    return request("/api/ocr/extract", {
      method: "POST",
      body: formData,
      signal,
    });
  },
  extractAndTranslate: (
    file,
    { sourceLanguage = "auto", targetLanguage = "Hindi", saveToHistory = true } = {},
    signal
  ) => {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("source_language", sourceLanguage);
    formData.append("target_language", targetLanguage);
    formData.append("save_to_history", String(saveToHistory));
    return request("/api/ocr/translate", {
      method: "POST",
      body: formData,
      signal,
    });
  },
};

export function buildVoiceWebSocketUrl(sessionId) {
  const wsBase = API_BASE_URL.replace(/^http/i, "ws");
  const token = getAuthToken() || "";
  const params = new URLSearchParams({ token });
  return `${wsBase}/ws/voice/${encodeURIComponent(sessionId)}?${params.toString()}`;
}

export const voiceApi = {
  listVoices: (signal) => request("/api/voice/voices", { signal }),
  transcribe: (audioBlob, language = "auto", signal) => {
    const formData = new FormData();
    formData.append("audio", audioBlob, audioBlob.name || "recording.webm");
    formData.append("language", language);
    return request("/api/voice/transcribe", {
      method: "POST",
      body: formData,
      signal,
      timeoutMs: 35000,
    });
  },
  translate: (payload, signal) =>
    request("/api/voice/translate", {
      method: "POST",
      body: payload,
      signal,
    }),
  speak: ({ text, language, voice, responseFormat = "json" }, signal) =>
    request("/api/voice/speak", {
      method: "POST",
      body: {
        text,
        language,
        voice: voice || null,
        response_format: responseFormat,
      },
      signal,
      timeoutMs: 35000,
    }),
  process: (
    audioBlob,
    {
      sourceLanguage = "auto",
      targetLanguage = "Hindi",
      voice = "",
      sessionId = "",
      saveToHistory = true,
    } = {},
    signal
  ) => {
    const formData = new FormData();
    formData.append("audio", audioBlob, audioBlob.name || "recording.webm");
    formData.append("source_language", sourceLanguage);
    formData.append("target_language", targetLanguage);
    if (voice) formData.append("voice", voice);
    if (sessionId) formData.append("session_id", sessionId);
    formData.append("save_to_history", String(saveToHistory));
    return request("/api/voice/process", {
      method: "POST",
      body: formData,
      signal,
      timeoutMs: 45000,
    });
  },
  createSession: (payload) =>
    request("/api/voice/sessions", { method: "POST", body: payload }),
  listSessions: ({ limit = 20, offset = 0 } = {}, signal) =>
    request(`/api/voice/sessions?limit=${limit}&offset=${offset}`, { signal }),
  getSession: (sessionId, signal) =>
    request(`/api/voice/sessions/${encodeURIComponent(sessionId)}`, { signal }),
  updateSession: (sessionId, payload) =>
    request(`/api/voice/sessions/${encodeURIComponent(sessionId)}`, {
      method: "PATCH",
      body: payload,
    }),
  deleteSession: (sessionId) =>
    request(`/api/voice/sessions/${encodeURIComponent(sessionId)}`, {
      method: "DELETE",
    }),
  clearSessions: () => request("/api/voice/sessions", { method: "DELETE" }),
};

export const evaluationApi = {
  datasets: (signal) => request("/api/evaluation/datasets", { signal }),
  summary: (signal) => request("/api/evaluation/summary", { signal }),
  results: (
    {
      suiteType = "",
      status = "",
      language = "",
      category = "",
      lengthBucket = "",
      search = "",
      runId = "",
      sortBy = "created_at",
      sortDir = "desc",
      limit = 50,
      offset = 0,
    } = {},
    signal
  ) => {
    const params = new URLSearchParams({
      sort_by: sortBy,
      sort_dir: sortDir,
      limit: String(limit),
      offset: String(offset),
    });
    if (suiteType) params.set("suite_type", suiteType);
    if (status) params.set("status", status);
    if (language.trim()) params.set("language", language.trim());
    if (category) params.set("category", category);
    if (lengthBucket) params.set("length_bucket", lengthBucket);
    if (search.trim()) params.set("search", search.trim());
    if (runId) params.set("run_id", runId);
    return request(`/api/evaluation/results?${params.toString()}`, { signal });
  },
  getResult: (testId, signal) =>
    request(`/api/evaluation/results/${testId}`, { signal }),
  deleteResult: (testId) =>
    request(`/api/evaluation/results/${testId}`, { method: "DELETE" }),
  deleteRun: (runId) =>
    request(`/api/evaluation/runs/${encodeURIComponent(runId)}`, {
      method: "DELETE",
    }),
  runTranslation: (payload) =>
    request("/api/evaluation/translation/run", {
      method: "POST",
      body: payload,
      timeoutMs: 120000,
    }),
  runLanguageDetection: (payload) =>
    request("/api/evaluation/language-detection/run", {
      method: "POST",
      body: payload,
      timeoutMs: 30000,
    }),
  runTts: (payload) =>
    request("/api/evaluation/tts/run", {
      method: "POST",
      body: payload,
      timeoutMs: 90000,
    }),
  runStt: ({
    file,
    referenceTranscript,
    expectedLanguage = "English",
    languageHint = "auto",
    condition = "clear",
  }) => {
    const formData = new FormData();
    formData.append("audio", file);
    formData.append("reference_transcript", referenceTranscript);
    formData.append("expected_language", expectedLanguage);
    formData.append("language_hint", languageHint);
    formData.append("condition", condition);
    return request("/api/evaluation/stt/run", {
      method: "POST",
      body: formData,
      timeoutMs: 45000,
    });
  },
  downloadExport: async (format = "csv", suiteType = "") => {
    const token = getAuthToken();
    const params = new URLSearchParams({ format });
    if (suiteType) params.set("suite_type", suiteType);
    const response = await fetch(
      `${API_BASE_URL}/api/evaluation/export?${params.toString()}`,
      {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      }
    );
    if (!response.ok) {
      throw new ApiError("Could not export evaluation results.", {
        status: response.status,
      });
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `omnilang-evaluation-results.${format}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};
