import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import NeuralGlobe from "../components/NeuralGlobe";

import {
  Activity,
  AlertCircle,
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Camera,
  Check,
  Clock3,
  Copy,
  FileText,
  Globe2,
  History,
  Image as ImageIcon,
  Languages,
  Loader2,
  MessagesSquare,
  Mic,
  Pencil,
  Plus,
  Search,
  Settings,
  Sparkles,
  Trash2,
  Upload,
  X,
  Zap,
} from "lucide-react";

import Sidebar from "../components/dashboard/Sidebar";
import Topbar from "../components/dashboard/Topbar";
import LiveCameraPage from "../components/dashboard/LiveCameraPage";
import NormalVoicePage from "../components/voice/NormalVoicePage";
import LiveConversationPanel from "../components/voice/LiveConversationPanel";
import ModelEvaluationPage from "../components/evaluation/ModelEvaluationPage";
import {
  authApi,
  documentsApi,
  glossaryApi,
  historyApi,
  languagesApi,
  ocrApi,
  systemApi,
  translationApi,
  userApi,
} from "../services/api";
import {
  clearAuthSession,
  getStoredUser,
  updateStoredUser,
} from "../utils/auth";
import { CameraOcrEngine } from "../utils/ocr";
import { languageOptions as fallbackLanguages } from "../utils/translation";

function formatHistoryTime(isoString) {
  if (!isoString) return "Just now";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;

  const diffMs = Date.now() - date.getTime();
  const diffMins = Math.floor(diffMs / 60000);
  if (diffMins < 1) return "Just now";
  if (diffMins < 60) return `${diffMins}m ago`;

  const diffHours = Math.floor(diffMins / 60);
  if (diffHours < 24) return `${diffHours}h ago`;

  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

/* =========================
   MAIN DASHBOARD
========================= */

export default function Dashboard() {
  const navigate = useNavigate();

  const [activePage, setActivePage] = useState("overview");
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  const [user, setUser] = useState(() => getStoredUser());
  const [languages, setLanguages] = useState(fallbackLanguages);
  const [backendInfo, setBackendInfo] = useState({
    status: "connecting",
    provider: "backend",
    redisCacheActive: false,
  });

  const [sourceLanguage, setSourceLanguage] = useState("English");
  const [targetLanguage, setTargetLanguage] = useState("Hindi");

  const [input, setInput] = useState(
    "Technology brings people closer, no matter where they are."
  );
  const [translationState, setTranslationState] = useState({
    translatedText: "",
    detectedLanguage: null,
    provider: "",
    cacheHit: false,
    latencyMs: null,
    loading: false,
    error: "",
  });

  const [history, setHistory] = useState([]);
  const [historyMeta, setHistoryMeta] = useState({
    total: 0,
    hasMore: false,
    loading: true,
    error: "",
  });
  const [searchTerm, setSearchTerm] = useState("");
  const [copied, setCopied] = useState(false);

  const [glossary, setGlossary] = useState([]);
  const [glossaryMeta, setGlossaryMeta] = useState({
    loading: true,
    error: "",
  });

  const previewAbortRef = useRef(null);
  const previewTimerRef = useRef(null);
  const inFlightSaveRef = useRef(false);
  const lastPreviewRef = useRef({ key: "", result: null });

  // Handle 401 unauthorized events globally
  useEffect(() => {
    const onUnauthorized = () => {
      clearAuthSession();
      navigate("/login", { replace: true });
    };
    window.addEventListener("omnilang:unauthorized", onUnauthorized);
    return () =>
      window.removeEventListener("omnilang:unauthorized", onUnauthorized);
  }, [navigate]);

  // Initial load: health, languages, user profile, history, glossary
  useEffect(() => {
    const controller = new AbortController();

    async function bootstrap() {
      const [healthRes, langRes, meRes, histRes, glossRes] =
        await Promise.allSettled([
          systemApi.health(controller.signal),
          languagesApi.list(true, controller.signal),
          authApi.me(controller.signal),
          historyApi.list({ limit: 25, offset: 0 }, controller.signal),
          glossaryApi.list({}, controller.signal),
        ]);

      if (controller.signal.aborted) return;

      if (healthRes.status === "fulfilled") {
        setBackendInfo({
          status: "online",
          provider: healthRes.value.translation_provider || "backend",
          redisCacheActive: Boolean(healthRes.value.redis_cache_active),
        });
      } else {
        setBackendInfo({
          status: "offline",
          provider: "unavailable",
          redisCacheActive: false,
        });
      }

      if (langRes.status === "fulfilled" && Array.isArray(langRes.value?.languages)) {
        const names = langRes.value.languages.map((item) => item.name);
        if (names.length > 0) {
          setLanguages(names);
        }
      }

      if (meRes.status === "fulfilled") {
        setUser(meRes.value);
        updateStoredUser(meRes.value);
        if (meRes.value?.preferred_language) {
          setTargetLanguage((current) =>
            current === "Hindi" && meRes.value.preferred_language !== "English"
              ? meRes.value.preferred_language
              : current
          );
        }
      }

      if (histRes.status === "fulfilled") {
        setHistory(histRes.value.items || []);
        setHistoryMeta({
          total: histRes.value.total || 0,
          hasMore: Boolean(histRes.value.has_more),
          loading: false,
          error: "",
        });
      } else {
        setHistoryMeta({
          total: 0,
          hasMore: false,
          loading: false,
          error: histRes.reason?.message || "Failed to load translation history.",
        });
      }

      if (glossRes.status === "fulfilled") {
        setGlossary(glossRes.value.items || []);
        setGlossaryMeta({ loading: false, error: "" });
      } else {
        setGlossaryMeta({
          loading: false,
          error: glossRes.reason?.message || "Failed to load glossary.",
        });
      }
    }

    bootstrap();
    return () => controller.abort();
  }, []);

  // Debounced history search (300ms)
  const isFirstSearchMount = useRef(true);
  useEffect(() => {
    if (isFirstSearchMount.current) {
      isFirstSearchMount.current = false;
      return;
    }

    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setHistoryMeta((prev) => ({ ...prev, loading: true, error: "" }));
      try {
        const res = await historyApi.list(
          { search: searchTerm, limit: 25, offset: 0 },
          controller.signal
        );
        setHistory(res.items || []);
        setHistoryMeta({
          total: res.total || 0,
          hasMore: Boolean(res.has_more),
          loading: false,
          error: "",
        });
      } catch (err) {
        if (err?.name === "AbortError") return;
        setHistoryMeta((prev) => ({
          ...prev,
          loading: false,
          error: err?.message || "Failed to search translation history.",
        }));
      }
    }, 300);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [searchTerm]);

  const loadMoreHistory = async () => {
    if (!historyMeta.hasMore || historyMeta.loading) return;
    setHistoryMeta((prev) => ({ ...prev, loading: true }));
    try {
      const res = await historyApi.list({
        search: searchTerm,
        limit: 25,
        offset: history.length,
      });
      setHistory((prev) => [...prev, ...(res.items || [])]);
      setHistoryMeta({
        total: res.total || 0,
        hasMore: Boolean(res.has_more),
        loading: false,
        error: "",
      });
    } catch (err) {
      setHistoryMeta((prev) => ({
        ...prev,
        loading: false,
        error: err?.message || "Failed to load more history.",
      }));
    }
  };

  const runTranslation = useCallback(
    async ({ saveToHistory = false } = {}) => {
      const cleanText = input.trim();
      if (!cleanText) {
        setTranslationState({
          translatedText: "",
          detectedLanguage: null,
          provider: "",
          cacheHit: false,
          latencyMs: null,
          loading: false,
          error: "",
        });
        return;
      }

      const normalizedSource =
        sourceLanguage === "Auto Detect" ? "auto" : sourceLanguage;
      const requestKey = `${normalizedSource}|${targetLanguage}|${cleanText}`;

      // If preview already translated this exact input, save directly to history without re-calling provider
      if (
        saveToHistory &&
        lastPreviewRef.current.key === requestKey &&
        lastPreviewRef.current.result?.translated_text
      ) {
        const cachedRes = lastPreviewRef.current.result;
        try {
          const saved = await historyApi.create({
            source_language: cachedRes.source_language,
            target_language: cachedRes.target_language,
            detected_language: cachedRes.detected_language,
            source_text: cleanText,
            translated_text: cachedRes.translated_text,
            provider: cachedRes.provider,
            source_type: "text",
          });
          setHistory((prev) => [saved, ...prev]);
          setHistoryMeta((prev) => ({ ...prev, total: prev.total + 1 }));
          return;
        } catch {
          // Fall through to full /api/translate call if direct save failed
        }
      }

      if (!saveToHistory && (lastPreviewRef.current.key === requestKey || inFlightSaveRef.current)) {
        return;
      }

      if (saveToHistory && previewTimerRef.current) {
        clearTimeout(previewTimerRef.current);
        previewTimerRef.current = null;
      }

      previewAbortRef.current?.abort();
      const controller = new AbortController();
      previewAbortRef.current = controller;
      if (saveToHistory) {
        inFlightSaveRef.current = true;
      }

      setTranslationState((prev) => ({ ...prev, loading: true, error: "" }));

      try {
        const res = await translationApi.translate(
          {
            text: cleanText,
            source_language: normalizedSource,
            target_language: targetLanguage,
            source_type: "text",
            save_to_history: saveToHistory,
          },
          controller.signal
        );

        lastPreviewRef.current = { key: requestKey, result: res };
        setTranslationState({
          translatedText: res.translated_text,
          detectedLanguage: res.detected_language,
          provider: res.provider,
          cacheHit: Boolean(res.cache_hit),
          latencyMs: res.latency_ms ?? null,
          loading: false,
          error: "",
        });

        if (saveToHistory && res.history_id) {
          const newEntry = {
            id: res.history_id,
            source_language: res.source_language,
            target_language: res.target_language,
            detected_language: res.detected_language,
            source_text: res.source_text,
            translated_text: res.translated_text,
            provider: res.provider,
            source_type: "text",
            created_at: new Date().toISOString(),
          };
          setHistory((prev) => [newEntry, ...prev]);
          setHistoryMeta((prev) => ({ ...prev, total: prev.total + 1 }));
        }
      } catch (err) {
        if (err?.name === "AbortError") {
          if (previewAbortRef.current === controller) {
            setTranslationState((prev) => ({ ...prev, loading: false }));
          }
          return;
        }
        setTranslationState((prev) => ({
          ...prev,
          loading: false,
          error:
            err?.message ||
            "Translation failed. Check your backend connection and provider settings.",
        }));
      } finally {
        if (saveToHistory) {
          inFlightSaveRef.current = false;
        }
      }
    },
    [input, sourceLanguage, targetLanguage]
  );

  // Debounced live translation preview (600ms) on Overview & Text Translation pages
  useEffect(() => {
    if (activePage !== "overview" && activePage !== "translate") {
      return;
    }

    if (!input.trim()) {
      lastPreviewRef.current = { key: "", result: null };
      return;
    }

    previewTimerRef.current = setTimeout(() => {
      runTranslation({ saveToHistory: false });
    }, 600);

    return () => {
      if (previewTimerRef.current) {
        clearTimeout(previewTimerRef.current);
        previewTimerRef.current = null;
      }
    };
  }, [activePage, input, runTranslation]);

  const translate = () => {
    runTranslation({ saveToHistory: true });
  };

  const addHistoryEntry = useCallback((entry) => {
    setHistory((previous) => [entry, ...previous]);
    setHistoryMeta((prev) => ({ ...prev, total: prev.total + 1 }));
  }, []);

  const copyTranslation = async () => {
    if (!translationState.translatedText) return;
    try {
      await navigator.clipboard.writeText(translationState.translatedText);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  /* =========================
     PAGE ROUTING
  ========================= */

  const renderPage = () => {
    switch (activePage) {
      case "translate":
        return (
          <TranslationPage
            languages={languages}
            input={input}
            setInput={setInput}
            sourceLanguage={sourceLanguage}
            setSourceLanguage={setSourceLanguage}
            targetLanguage={targetLanguage}
            setTargetLanguage={setTargetLanguage}
            translationState={translationState}
            onTranslate={translate}
            onCopy={copyTranslation}
            copied={copied}
          />
        );

      case "camera":
        return (
          <LiveCameraPage
            languages={languages}
            sourceLanguage={sourceLanguage}
            setSourceLanguage={setSourceLanguage}
            targetLanguage={targetLanguage}
            setTargetLanguage={setTargetLanguage}
            onSaveHistory={addHistoryEntry}
            onOpenInWorkspace={(capturedText) => {
              setInput(capturedText);
              setActivePage("translate");
            }}
          />
        );

      case "voice":
        return (
          <NormalVoicePage
            languages={languages}
            sourceLanguage={sourceLanguage}
            setSourceLanguage={setSourceLanguage}
            targetLanguage={targetLanguage}
            setTargetLanguage={setTargetLanguage}
            onSaveHistory={addHistoryEntry}
          />
        );

      case "live-conversation":
        return (
          <LiveConversationPanel
            languages={languages}
            onSaveHistory={addHistoryEntry}
          />
        );

      case "image":
        return (
          <UploadPage
            type="image"
            sourceLanguage={sourceLanguage}
            targetLanguage={targetLanguage}
            onSaveHistory={addHistoryEntry}
          />
        );

      case "documents":
        return (
          <UploadPage
            type="document"
            sourceLanguage={sourceLanguage}
            targetLanguage={targetLanguage}
            onSaveHistory={addHistoryEntry}
          />
        );

      case "evaluation":
        return <ModelEvaluationPage languages={languages} />;

      case "history":
        return (
          <HistoryPage
            history={history}
            setHistory={setHistory}
            historyMeta={historyMeta}
            setHistoryMeta={setHistoryMeta}
            searchTerm={searchTerm}
            setSearchTerm={setSearchTerm}
            onLoadMore={loadMoreHistory}
          />
        );

      case "glossary":
        return (
          <GlossaryPage
            languages={languages}
            glossary={glossary}
            setGlossary={setGlossary}
            glossaryMeta={glossaryMeta}
          />
        );

      case "settings":
        return (
          <SettingsPage
            languages={languages}
            user={user}
            setUser={setUser}
            backendInfo={backendInfo}
          />
        );

      default:
        return (
          <OverviewPage
            setActivePage={setActivePage}
            languages={languages}
            history={history}
            historyTotal={historyMeta.total}
            backendInfo={backendInfo}
            input={input}
            setInput={setInput}
            sourceLanguage={sourceLanguage}
            setSourceLanguage={setSourceLanguage}
            targetLanguage={targetLanguage}
            setTargetLanguage={setTargetLanguage}
            translationState={translationState}
            onTranslate={translate}
            onCopy={copyTranslation}
            copied={copied}
          />
        );
    }
  };

  return (
    <div className="dashboard-shell">
      <Sidebar
        activePage={activePage}
        setActivePage={setActivePage}
        collapsed={collapsed}
        setCollapsed={setCollapsed}
        mobileOpen={mobileOpen}
        setMobileOpen={setMobileOpen}
        user={user}
      />

      <div className={`dashboard-main ${collapsed ? "main-expanded" : ""}`}>
        <Topbar
          activePage={activePage}
          mobileOpen={mobileOpen}
          setMobileOpen={setMobileOpen}
          user={user}
          backendStatus={backendInfo.status}
        />

        <main className="dashboard-content">{renderPage()}</main>
      </div>
    </div>
  );
}

/* =========================
   OVERVIEW PAGE
========================= */

function OverviewPage(props) {
  const { setActivePage, history, historyTotal, languages, backendInfo } = props;
  const concreteLanguagesCount = languages.filter(
    (item) => item !== "Auto Detect"
  ).length;

  return (
    <div className="workspace-page omni-overview">
      {/* HERO SECTION */}
      <section className="omni-hero">
        <div className="hero-grid-bg" />

        <div className="hero-content">
          <span className="hero-status">
            <span className="status-pulse" />
            OMNILANG INTELLIGENCE SYSTEM
          </span>

          <h1>
            Communication,
            <br />
            <span>without limits.</span>
          </h1>

          <p>
            One intelligent space to translate, understand and connect with the
            world.
          </p>

          <div className="hero-actions">
            <button
              className="hero-primary"
              onClick={() => setActivePage("translate")}
              type="button"
            >
              Start translating
              <ArrowRight size={17} />
            </button>

            <button
              className="hero-secondary"
              onClick={() => setActivePage("history")}
              type="button"
            >
              Explore activity
              <ArrowUpRight size={16} />
            </button>
          </div>

          <div className="hero-micro-stats">
            <div>
              <strong>{String(concreteLanguagesCount).padStart(2, "0")}</strong>
              <span>Supported languages</span>
            </div>

            <div>
              <strong>01</strong>
              <span>Unified workspace</span>
            </div>

            <div>
              <strong>∞</strong>
              <span>Ways to connect</span>
            </div>
          </div>
        </div>

        {/* 3D NEURAL GLOBE */}
        <div className="hero-visual neural-globe-container">
          <div className="globe-coordinate coordinate-one">28.6139° N</div>
          <div className="globe-coordinate coordinate-two">
            AI / LANGUAGE CORE
          </div>

          <div className="neural-globe-stage">
            <NeuralGlobe />
          </div>

          <div className="globe-center-label">
            <span>NEURAL NETWORK</span>
            <strong>ACTIVE</strong>
          </div>
        </div>

        <div className="hero-bottom-label">
          <span>GLOBAL COMMUNICATION LAYER</span>
          <span>BEYOND LANGUAGE. CONNECTED BY AI.</span>
        </div>
      </section>

      {/* SYSTEM OVERVIEW */}
      <div className="section-heading">
        <div>
          <span className="page-eyebrow">SYSTEM OVERVIEW</span>
          <h2>Your intelligence space</h2>
        </div>

        <div className="system-live">
          <span className="status-pulse" />
          {backendInfo.status === "online"
            ? "BACKEND ONLINE"
            : backendInfo.status === "offline"
              ? "BACKEND OFFLINE"
              : "CONNECTING"}
        </div>
      </div>

      <div className="overview-stats">
        <StatCard
          icon={<Languages />}
          label="Translations"
          value={String(historyTotal).padStart(2, "0")}
          detail="Saved in database"
        />

        <StatCard
          icon={<Globe2 />}
          label="Languages"
          value={String(concreteLanguagesCount).padStart(2, "0")}
          detail="Auto-detect supported"
        />

        <StatCard
          icon={<Activity />}
          label="Workspace"
          value={backendInfo.status === "online" ? "Online" : "Offline"}
          detail={
            backendInfo.redisCacheActive
              ? "Redis cache active"
              : "FastAPI connected"
          }
        />

        <StatCard
          icon={<Zap />}
          label="AI Engine"
          value={(backendInfo.provider || "API").toUpperCase()}
          detail="Server-side provider"
        />
      </div>

      {/* MAIN WORKSPACE */}
      <div className="workspace-grid">
        <div className="workspace-primary">
          <div className="section-heading translation-section-heading">
            <div>
              <span className="page-eyebrow">LANGUAGE INTELLIGENCE</span>
              <h2>Translation workspace</h2>
            </div>

            <span className="preview-chip">
              <Sparkles size={13} />
              LIVE API
            </span>
          </div>

          <TranslationPage {...props} compact />

          {/* RECENT ACTIVITY */}
          <div className="recent-panel">
            <div className="panel-heading">
              <div>
                <span className="page-eyebrow">YOUR ACTIVITY</span>
                <h2>Recent translations</h2>
              </div>

              <button onClick={() => setActivePage("history")} type="button">
                View history
                <ArrowUpRight size={15} />
              </button>
            </div>

            <div className="recent-list">
              {history.slice(0, 3).map((item) => (
                <div className="recent-item" key={item.id}>
                  <div className="recent-icon">
                    <Languages size={17} />
                  </div>

                  <div className="recent-copy">
                    <strong>
                      {item.source_language}
                      <ArrowRight size={12} />
                      {item.target_language}
                    </strong>

                    <span>{item.source_text}</span>
                  </div>

                  <small>{formatHistoryTime(item.created_at)}</small>
                </div>
              ))}

              {history.length === 0 && (
                <p className="empty-state">No translations yet.</p>
              )}
            </div>
          </div>
        </div>

        {/* RIGHT SIDEBAR */}
        <aside className="workspace-secondary">
          <div className="quick-panel">
            <div className="panel-heading">
              <div>
                <span className="page-eyebrow">CAPABILITIES</span>
                <h2>Explore intelligence</h2>
              </div>
            </div>

            <QuickTool
              icon={<Camera />}
              title="Live Camera"
              description="OCR & visual translation"
              onClick={() => setActivePage("camera")}
            />

            <QuickTool
              icon={<Mic />}
              title="Voice Translation"
              description="Record, translate & listen"
              onClick={() => setActivePage("voice")}
            />

            <QuickTool
              icon={<MessagesSquare />}
              title="Live Conversation"
              description="Two-way interpreter mode"
              onClick={() => setActivePage("live-conversation")}
            />

            <QuickTool
              icon={<ImageIcon />}
              title="Image Translation"
              description="Visual text recognition"
              onClick={() => setActivePage("image")}
            />

            <QuickTool
              icon={<FileText />}
              title="Documents"
              description="Document workspace"
              onClick={() => setActivePage("documents")}
            />

            <QuickTool
              icon={<BookOpen />}
              title="Personal Glossary"
              description="Your saved terminology"
              onClick={() => setActivePage("glossary")}
            />
          </div>

          {/* VISION PANEL */}
          <div className="insight-panel">
            <div className="insight-icon">
              <Sparkles size={19} />
            </div>

            <span className="page-eyebrow">THE OMNILANG VISION</span>

            <h3>Language is only the beginning.</h3>

            <p>
              Build connections through context, culture and intelligent
              communication.
            </p>

            <div className="insight-decoration">
              <div />
              <div />
              <div />
              <div />
              <div />
            </div>
          </div>

          {/* ENGINE STATUS */}
          <div className="engine-status-panel">
            <div className="engine-status-top">
              <span className="page-eyebrow">ENGINE STATUS</span>
              <Activity size={17} />
            </div>

            <strong>
              {backendInfo.status === "online"
                ? `Connected (${backendInfo.provider})`
                : "Backend unreachable"}
            </strong>

            <p>
              {backendInfo.status === "online"
                ? "Authenticated requests, private SQLite storage, and translation API routing are active."
                : "Start the FastAPI server at VITE_API_BASE_URL to enable live API calls."}
            </p>

            <div className="engine-status-line">
              <span />
            </div>

            <small>
              {backendInfo.redisCacheActive
                ? "REDIS CACHE CONNECTED"
                : "FASTAPI LIVE ENGINE"}
            </small>
          </div>
        </aside>
      </div>
    </div>
  );
}

/* =========================
   STAT CARD
========================= */

function StatCard({ icon, label, value, detail }) {
  return (
    <div className="stat-card">
      <div className="stat-card-top">
        <div className="stat-icon">{icon}</div>

        <span className="stat-change">
          <Activity size={12} />
          LIVE
        </span>
      </div>

      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>

      {detail && <small className="stat-detail">{detail}</small>}
    </div>
  );
}

/* =========================
   TRANSLATION PAGE
========================= */

function TranslationPage({
  languages,
  input,
  setInput,
  sourceLanguage,
  setSourceLanguage,
  targetLanguage,
  setTargetLanguage,
  translationState,
  onTranslate,
  onCopy,
  copied,
  compact = false,
}) {
  const sourceOptions = useMemo(() => {
    const names = languages.filter((item) => item !== "Auto Detect");
    return ["Auto Detect", ...names];
  }, [languages]);

  const targetOptions = useMemo(
    () => languages.filter((item) => item !== "Auto Detect"),
    [languages]
  );

  const swapLanguages = () => {
    if (sourceLanguage === "Auto Detect") return;
    setSourceLanguage(targetLanguage);
    setTargetLanguage(sourceLanguage);
  };

  return (
    <div className={`translation-workspace ${compact ? "compact" : ""}`}>
      <div className="translation-toolbar">
        <div className="language-select">
          <label>FROM</label>

          <select
            value={sourceLanguage}
            onChange={(e) => setSourceLanguage(e.target.value)}
          >
            {sourceOptions.map((language) => (
              <option key={language}>{language}</option>
            ))}
          </select>
        </div>

        <button
          className="swap-languages"
          onClick={swapLanguages}
          title={
            sourceLanguage === "Auto Detect"
              ? "Cannot swap while Auto Detect is selected"
              : "Swap languages"
          }
          disabled={sourceLanguage === "Auto Detect"}
          type="button"
        >
          <ArrowRight size={17} />
        </button>

        <div className="language-select">
          <label>TO</label>

          <select
            value={targetLanguage}
            onChange={(e) => setTargetLanguage(e.target.value)}
          >
            {targetOptions.map((language) => (
              <option key={language}>{language}</option>
            ))}
          </select>
        </div>
      </div>

      <div className="translation-panels">
        <div className="translation-panel">
          <div className="editor-heading">
            <span>Your text</span>
            <span>{input.length} characters</span>
          </div>

          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Enter text to translate..."
            rows={compact ? 5 : 9}
          />

          <div className="editor-footer">
            <span>
              <Globe2 size={14} />
              {translationState.detectedLanguage
                ? `Detected: ${translationState.detectedLanguage}`
                : sourceLanguage}
            </span>

            <button
              type="button"
              onClick={() => setInput("")}
              title="Clear text"
            >
              <Trash2 size={15} />
              Clear
            </button>
          </div>
        </div>

        <div className="translation-panel result-panel">
          <div className="editor-heading">
            <span>Translation</span>

            <span className="ai-label">
              <Sparkles size={13} />
              {translationState.provider
                ? `${translationState.provider.toUpperCase()}${
                    translationState.cacheHit ? " · CACHE" : ""
                  }`
                : "OMNILANG AI"}
            </span>
          </div>

          <div className="translation-result">
            {translationState.loading ? (
              <span className="camera-translating-state">
                <Loader2 size={16} className="camera-spin" />
                Translating...
              </span>
            ) : translationState.error ? (
              <div className="camera-demo-notice">
                <strong>Translation Error</strong>
                <p>{translationState.error}</p>
              </div>
            ) : (
              translationState.translatedText ||
              "Your translation will appear here..."
            )}
          </div>

          <div className="editor-footer">
            <span>
              <Globe2 size={14} />
              {targetLanguage}
            </span>

            <button
              type="button"
              onClick={onCopy}
              disabled={!translationState.translatedText}
            >
              {copied ? <Check size={15} /> : <Copy size={15} />}
              {copied ? "Copied" : "Copy"}
            </button>
          </div>
        </div>
      </div>

      <div className="translation-actions">
        <span>
          <Zap size={14} />
          {translationState.latencyMs !== null
            ? `${
                translationState.cacheHit ? "Cache hit" : "API latency"
              }: ${translationState.latencyMs} ms`
            : "Connected to OMNILANG translation API"}
        </span>

        <button
          className="translate-button"
          onClick={onTranslate}
          disabled={!input.trim() || translationState.loading}
          type="button"
        >
          {translationState.loading ? (
            <Loader2 size={16} className="camera-spin" />
          ) : (
            <Sparkles size={16} />
          )}
          {translationState.loading ? "Translating..." : "Translate & Save"}
          <ArrowRight size={16} />
        </button>
      </div>
    </div>
  );
}

/* =========================
   QUICK TOOL
========================= */

function QuickTool({ icon, title, description, onClick }) {
  return (
    <button className="quick-tool" onClick={onClick} type="button">
      <span className="quick-tool-icon">{icon}</span>

      <span className="quick-tool-copy">
        <strong>{title}</strong>
        <small>{description}</small>
      </span>

      <ArrowUpRight size={16} />
    </button>
  );
}

/* =========================
   HISTORY PAGE
========================= */

function HistoryPage({
  history,
  setHistory,
  historyMeta,
  setHistoryMeta,
  searchTerm,
  setSearchTerm,
  onLoadMore,
}) {
  const [busyId, setBusyId] = useState(null);
  const [clearing, setClearing] = useState(false);

  const deleteEntry = async (id) => {
    setBusyId(id);
    try {
      await historyApi.remove(id);
      setHistory((prev) => prev.filter((item) => item.id !== id));
      setHistoryMeta((prev) => ({
        ...prev,
        total: Math.max(0, prev.total - 1),
      }));
    } catch (err) {
      setHistoryMeta((prev) => ({
        ...prev,
        error: err?.message || "Could not delete history entry.",
      }));
    } finally {
      setBusyId(null);
    }
  };

  const clearAll = async () => {
    setClearing(true);
    try {
      await historyApi.clear();
      setHistory([]);
      setHistoryMeta((prev) => ({ ...prev, total: 0, hasMore: false }));
    } catch (err) {
      setHistoryMeta((prev) => ({
        ...prev,
        error: err?.message || "Could not clear translation history.",
      }));
    } finally {
      setClearing(false);
    }
  };

  return (
    <div className="workspace-page">
      <PageTitle
        eyebrow="YOUR ACTIVITY"
        title="Translation history"
        description="Review, search, and manage your private translation history."
        icon={<History />}
      />

      <div className="history-toolbar">
        <div className="history-search">
          <Search size={17} />

          <input
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search translations..."
          />
        </div>

        <button
          className="secondary-action"
          onClick={clearAll}
          disabled={clearing || history.length === 0}
          type="button"
        >
          {clearing ? (
            <Loader2 size={15} className="camera-spin" />
          ) : (
            <Trash2 size={15} />
          )}
          Clear history
        </button>
      </div>

      {historyMeta.error && (
        <div className="camera-alert error" role="alert">
          <AlertCircle size={16} />
          <span>{historyMeta.error}</span>
        </div>
      )}

      <div className="history-list">
        {history.map((item) => (
          <div className="history-card" key={item.id}>
            <div className="history-card-top">
              <span>
                <Languages size={16} />
                {item.source_language}
                <ArrowRight size={14} />
                {item.target_language}
              </span>

              <div className="history-card-actions">
                <small>
                  <Clock3 size={13} />
                  {formatHistoryTime(item.created_at)}
                </small>

                <button
                  type="button"
                  className="icon-delete-btn"
                  onClick={() => deleteEntry(item.id)}
                  disabled={busyId === item.id}
                  title="Delete entry"
                  aria-label="Delete history entry"
                >
                  {busyId === item.id ? (
                    <Loader2 size={14} className="camera-spin" />
                  ) : (
                    <Trash2 size={14} />
                  )}
                </button>
              </div>
            </div>

            <div className="history-text-grid">
              <div>
                <label>ORIGINAL</label>
                <p>{item.source_text}</p>
              </div>

              <div>
                <label>TRANSLATION</label>
                <p>{item.translated_text}</p>
              </div>
            </div>
          </div>
        ))}

        {historyMeta.loading && history.length === 0 && (
          <div className="empty-state">
            <Loader2 size={24} className="camera-spin" />
            <p>Loading history...</p>
          </div>
        )}

        {!historyMeta.loading && history.length === 0 && (
          <div className="empty-state">
            <History size={30} />
            <h3>No translations found</h3>
            <p>Your private translation history will appear here.</p>
          </div>
        )}

        {historyMeta.hasMore && (
          <button
            type="button"
            className="secondary-action"
            onClick={onLoadMore}
            disabled={historyMeta.loading}
          >
            {historyMeta.loading ? "Loading..." : "Load more entries"}
          </button>
        )}
      </div>
    </div>
  );
}

/* =========================
   GLOSSARY PAGE
========================= */

function GlossaryPage({ languages, glossary, setGlossary, glossaryMeta }) {
  const concreteLanguages = useMemo(
    () => languages.filter((item) => item !== "Auto Detect"),
    [languages]
  );

  const [term, setTerm] = useState("");
  const [meaning, setMeaning] = useState("");
  const [language, setLanguage] = useState("Hindi");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const [editingId, setEditingId] = useState(null);
  const [editDraft, setEditDraft] = useState({
    term: "",
    meaning: "",
    language: "Hindi",
  });

  const addTerm = async (e) => {
    e.preventDefault();
    if (!term.trim() || !meaning.trim()) return;

    setSubmitting(true);
    setError("");
    try {
      const created = await glossaryApi.create({
        term: term.trim(),
        meaning: meaning.trim(),
        language,
      });
      setGlossary((previous) => [created, ...previous]);
      setTerm("");
      setMeaning("");
    } catch (err) {
      setError(err?.message || "Failed to add glossary term.");
    } finally {
      setSubmitting(false);
    }
  };

  const startEdit = (item) => {
    setEditingId(item.id);
    setEditDraft({
      term: item.term,
      meaning: item.meaning,
      language: item.language,
    });
  };

  const saveEdit = async (id) => {
    if (!editDraft.term.trim() || !editDraft.meaning.trim()) return;
    setError("");
    try {
      const updated = await glossaryApi.update(id, {
        term: editDraft.term.trim(),
        meaning: editDraft.meaning.trim(),
        language: editDraft.language,
      });
      setGlossary((prev) =>
        prev.map((item) => (item.id === id ? updated : item))
      );
      setEditingId(null);
    } catch (err) {
      setError(err?.message || "Failed to update glossary entry.");
    }
  };

  const removeTerm = async (id) => {
    setError("");
    try {
      await glossaryApi.remove(id);
      setGlossary((previous) => previous.filter((item) => item.id !== id));
    } catch (err) {
      setError(err?.message || "Failed to delete glossary entry.");
    }
  };

  return (
    <div className="workspace-page">
      <PageTitle
        eyebrow="PERSONAL LANGUAGE MEMORY"
        title="Your glossary"
        description="Save, edit, and organize your personal multilingual terminology."
        icon={<BookOpen />}
      />

      <form className="glossary-form" onSubmit={addTerm}>
        <div className="glossary-input">
          <label>WORD OR PHRASE</label>

          <input
            value={term}
            onChange={(e) => setTerm(e.target.value)}
            placeholder="Enter a word or phrase"
            required
          />
        </div>

        <div className="glossary-input">
          <label>MEANING</label>

          <input
            value={meaning}
            onChange={(e) => setMeaning(e.target.value)}
            placeholder="Enter its meaning"
            required
          />
        </div>

        <div className="glossary-input">
          <label>LANGUAGE</label>

          <select
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
          >
            {concreteLanguages.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </div>

        <button
          className="translate-button"
          type="submit"
          disabled={submitting}
        >
          {submitting ? (
            <Loader2 size={16} className="camera-spin" />
          ) : (
            <Plus size={16} />
          )}
          {submitting ? "Saving..." : "Add term"}
        </button>
      </form>

      {(error || glossaryMeta.error) && (
        <div className="camera-alert error" role="alert">
          <AlertCircle size={16} />
          <span>{error || glossaryMeta.error}</span>
        </div>
      )}

      <div className="glossary-list">
        {glossary.map((item) => (
          <div className="glossary-card" key={item.id}>
            {editingId === item.id ? (
              <div className="glossary-edit-row">
                <input
                  value={editDraft.term}
                  onChange={(e) =>
                    setEditDraft((prev) => ({ ...prev, term: e.target.value }))
                  }
                  aria-label="Edit term"
                />
                <input
                  value={editDraft.meaning}
                  onChange={(e) =>
                    setEditDraft((prev) => ({
                      ...prev,
                      meaning: e.target.value,
                    }))
                  }
                  aria-label="Edit meaning"
                />
                <select
                  value={editDraft.language}
                  onChange={(e) =>
                    setEditDraft((prev) => ({
                      ...prev,
                      language: e.target.value,
                    }))
                  }
                  aria-label="Edit language"
                >
                  {concreteLanguages.map((lang) => (
                    <option key={lang}>{lang}</option>
                  ))}
                </select>
                <div className="glossary-card-actions">
                  <button
                    type="button"
                    onClick={() => saveEdit(item.id)}
                    title="Save changes"
                    aria-label="Save changes"
                  >
                    <Check size={16} />
                  </button>
                  <button
                    type="button"
                    onClick={() => setEditingId(null)}
                    title="Cancel"
                    aria-label="Cancel editing"
                  >
                    <X size={16} />
                  </button>
                </div>
              </div>
            ) : (
              <>
                <div>
                  <strong>{item.term}</strong>
                  <p>{item.meaning}</p>
                  <small>{item.language}</small>
                </div>

                <div className="glossary-card-actions">
                  <button
                    type="button"
                    onClick={() => startEdit(item)}
                    title="Edit term"
                    aria-label="Edit term"
                  >
                    <Pencil size={15} />
                  </button>

                  <button
                    type="button"
                    onClick={() => removeTerm(item.id)}
                    title="Remove term"
                    aria-label="Remove term"
                  >
                    <Trash2 size={16} />
                  </button>
                </div>
              </>
            )}
          </div>
        ))}

        {glossaryMeta.loading && glossary.length === 0 && (
          <div className="empty-state">
            <Loader2 size={24} className="camera-spin" />
            <p>Loading glossary...</p>
          </div>
        )}

        {!glossaryMeta.loading && glossary.length === 0 && (
          <div className="empty-state">
            <BookOpen size={30} />
            <h3>Your glossary is empty</h3>
            <p>Add your first word or phrase above.</p>
          </div>
        )}
      </div>
    </div>
  );
}

/* =========================
   UPLOAD PAGE
========================= */

function UploadPage({ type, sourceLanguage, targetLanguage, onSaveHistory }) {
  const isImage = type === "image";
  const [file, setFile] = useState(null);
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState("");
  const [ocrResult, setOcrResult] = useState({
    extractedText: "",
    translatedText: "",
    provider: "",
  });

  const handleFileChange = async (selectedFile) => {
    setFile(selectedFile || null);
    setError("");
    setOcrResult({ extractedText: "", translatedText: "", provider: "" });

    if (!selectedFile) return;

    if (!isImage) {
      setProcessing(true);
      try {
        const res = await documentsApi.translate(selectedFile, {
          sourceLanguage:
            sourceLanguage === "Auto Detect" ? "auto" : sourceLanguage,
          targetLanguage,
          saveToHistory: true,
        });

        setOcrResult({
          extractedText: res.extracted_text || "",
          translatedText: res.translated_text || "",
          provider: `${res.file_type?.toUpperCase() || "DOC"} · ${res.paragraph_count || 1} paragraphs · ${res.provider}`,
        });

        if (res.history_id) {
          onSaveHistory?.({
            id: res.history_id,
            source_language: res.source_language,
            target_language: res.target_language,
            detected_language: res.detected_language,
            source_text: res.extracted_text,
            translated_text: res.translated_text,
            provider: res.provider,
            source_type: "document",
            created_at: new Date().toISOString(),
          });
        }
      } catch (err) {
        setError(err?.message || "Failed to process and translate document.");
      } finally {
        setProcessing(false);
      }
      return;
    }

    setProcessing(true);
    try {
      let extractedText = "";
      let ocrProvider = "backend";

      try {
        const res = await ocrApi.extract(
          selectedFile,
          sourceLanguage === "Auto Detect" ? "English" : sourceLanguage
        );
        extractedText = (res.extracted_text || "").trim();
        ocrProvider = res.ocr_provider || "backend";
      } catch (backendErr) {
        if (backendErr?.status !== 503 && backendErr?.status !== 0) {
          throw backendErr;
        }
        const engine = new CameraOcrEngine();
        try {
          const clientRes = await engine.recognize(
            selectedFile,
            sourceLanguage === "Auto Detect" ? "English" : sourceLanguage
          );
          extractedText = clientRes.text;
          ocrProvider = "tesseract.js";
        } finally {
          await engine.terminate();
        }
      }

      if (!extractedText) {
        setError("No readable text was detected in this image.");
        return;
      }

      const translated = await translationApi.translate({
        text: extractedText,
        source_language:
          sourceLanguage === "Auto Detect" ? "auto" : sourceLanguage,
        target_language: targetLanguage,
        source_type: "image",
        save_to_history: true,
      });

      setOcrResult({
        extractedText,
        translatedText: translated.translated_text,
        provider: `${ocrProvider} + ${translated.provider}`,
      });

      if (translated.history_id) {
        onSaveHistory?.({
          id: translated.history_id,
          source_language: translated.source_language,
          target_language: translated.target_language,
          detected_language: translated.detected_language,
          source_text: translated.source_text,
          translated_text: translated.translated_text,
          provider: translated.provider,
          source_type: "image",
          created_at: new Date().toISOString(),
        });
      }
    } catch (err) {
      setError(err?.message || "Failed to process image.");
    } finally {
      setProcessing(false);
    }
  };

  return (
    <div className="workspace-page">
      <PageTitle
        eyebrow="MULTIMODAL TRANSLATION"
        title={isImage ? "Image translation" : "Document translation"}
        description={
          isImage
            ? "Upload an image to extract text via OCR and translate it through the backend."
            : "Upload a PDF, DOCX, or TXT document to extract paragraphs and translate them with Argos Translate."
        }
        icon={isImage ? <ImageIcon /> : <FileText />}
      />

      <label className="upload-zone">
        <input
          type="file"
          accept={isImage ? "image/*" : ".pdf,.docx,.txt"}
          hidden
          onChange={(e) => handleFileChange(e.target.files?.[0] || null)}
        />

        <div className="upload-icon">
          {processing ? (
            <Loader2 size={28} className="camera-spin" />
          ) : file ? (
            <Check size={28} />
          ) : (
            <Upload size={28} />
          )}
        </div>

        <h3>{file ? file.name : "Drop your file here"}</h3>

        <p>
          {processing
            ? "Extracting text and translating..."
            : file
              ? isImage
                ? "Image processed."
                : "Document processed and translated."
              : isImage
                ? "Choose an image from your device (PNG, JPG, WEBP)."
                : "Choose a PDF, DOCX, or TXT file."}
        </p>

        <span className="upload-browse">
          {file ? "Choose another file" : "Browse files"}
        </span>
      </label>

      {error && (
        <div className="camera-alert error" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}

      {ocrResult.extractedText && (
        <div className="translation-panels" style={{ marginTop: 18 }}>
          <div className="translation-panel">
            <div className="editor-heading">
              <span>Extracted text</span>
              <span>{ocrResult.provider}</span>
            </div>
            <div className="translation-result">{ocrResult.extractedText}</div>
          </div>

          <div className="translation-panel result-panel">
            <div className="editor-heading">
              <span>Translation ({targetLanguage})</span>
              <span className="ai-label">
                <Sparkles size={13} />
                API RESULT
              </span>
            </div>
            <div className="translation-result">{ocrResult.translatedText}</div>
          </div>
        </div>
      )}

      {!isImage && (
        <div className="upload-notice">
          <Sparkles size={17} />

          <div>
            <strong>PDF, DOCX &amp; TXT document engine active</strong>

            <p>
              Preserves paragraph structure and translates full documents through
              Argos Translate ({targetLanguage}).
            </p>
          </div>
        </div>
      )}
    </div>
  );
}

/* =========================
   SETTINGS PAGE
========================= */

function SettingsPage({ languages, user, setUser, backendInfo }) {
  const concreteLanguages = useMemo(
    () => languages.filter((item) => item !== "Auto Detect"),
    [languages]
  );

  const [defaultLanguage, setDefaultLanguage] = useState(
    user?.preferred_language || "English"
  );
  const [notifications, setNotifications] = useState(
    user?.notifications_enabled ?? true
  );
  const [saving, setSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState("");

  const savePreference = async (patch) => {
    setSaving(true);
    setStatusMessage("");
    try {
      const updated = await userApi.updateProfile(patch);
      setUser(updated);
      updateStoredUser(updated);
      setStatusMessage("Preferences saved.");
    } catch (err) {
      setStatusMessage(err?.message || "Failed to update preferences.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="workspace-page">
      <PageTitle
        eyebrow="PREFERENCES"
        title="Settings"
        description="Manage your OMNILANG account and workspace preferences."
        icon={<Settings />}
      />

      <div className="settings-list">
        <div className="settings-card">
          <div>
            <strong>Account</strong>
            <p>{user?.email || "Authenticated user"}</p>
          </div>

          <span className="settings-status">
            {user?.full_name || "ACTIVE USER"}
          </span>
        </div>

        <div className="settings-card">
          <div>
            <strong>Default language</strong>
            <p>Your preferred starting language.</p>
          </div>

          <select
            value={defaultLanguage}
            disabled={saving}
            onChange={(e) => {
              const next = e.target.value;
              setDefaultLanguage(next);
              savePreference({ preferred_language: next });
            }}
          >
            {concreteLanguages.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </div>

        <div className="settings-card">
          <div>
            <strong>Notifications</strong>
            <p>Manage workspace notification preferences.</p>
          </div>

          <button
            className={`toggle-button ${notifications ? "enabled" : ""}`}
            disabled={saving}
            onClick={() => {
              const next = !notifications;
              setNotifications(next);
              savePreference({ notifications_enabled: next });
            }}
            type="button"
            aria-label="Toggle notifications"
          >
            <span />
          </button>
        </div>

        <div className="settings-card">
          <div>
            <strong>Backend connection</strong>
            <p>
              Provider: {backendInfo.provider} ·{" "}
              {backendInfo.redisCacheActive
                ? "Redis cache enabled"
                : "Redis optional (disabled)"}
            </p>
          </div>

          <span className="settings-status">
            {backendInfo.status === "online" ? "API CONNECTED" : "OFFLINE"}
          </span>
        </div>

        {statusMessage && (
          <div className="camera-alert info" role="status">
            <Check size={16} />
            <span>{statusMessage}</span>
          </div>
        )}
      </div>
    </div>
  );
}

/* =========================
   SHARED PAGE TITLE
========================= */

function PageTitle({ eyebrow, title, description, icon }) {
  return (
    <div className="page-title-block">
      <div className="page-title-icon">{icon}</div>

      <div>
        <span className="page-eyebrow">{eyebrow}</span>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
    </div>
  );
}
