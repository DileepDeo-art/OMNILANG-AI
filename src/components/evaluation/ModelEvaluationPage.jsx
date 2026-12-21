import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Download,
  Eye,
  FileSpreadsheet,
  Globe2,
  Languages,
  Loader2,
  Mic,
  Play,
  RefreshCw,
  Search,
  Square,
  Trash2,
  Upload,
  Volume2,
  X,
  XCircle,
} from "lucide-react";

import { evaluationApi } from "../../services/api";
import { base64ToBlob } from "../../utils/audio";
import { languageOptions } from "../../utils/translation";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "translation", label: "Translation Benchmark" },
  { id: "stt", label: "Speech Recognition (STT)" },
  { id: "language-detection", label: "Language Detection" },
  { id: "tts-perf", label: "TTS & Performance" },
  { id: "results", label: "Detailed Results" },
];

function fmtScore(val, suffix = "", digits = 2) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `${Number(val).toFixed(digits)}${suffix}`;
}

export default function ModelEvaluationPage({ languages = languageOptions }) {
  const [activeTab, setActiveTab] = useState("overview");
  const [loading, setLoading] = useState(true);
  const [runningSuite, setRunningSuite] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const [statusMessage, setStatusMessage] = useState("");

  const [summary, setSummary] = useState(null);
  const [datasets, setDatasets] = useState(null);
  const [results, setResults] = useState([]);
  const [resultsTotal, setResultsTotal] = useState(0);

  // Translation benchmark run controls
  const [trMaxCases, setTrMaxCases] = useState(10);
  const [trConcurrency, setTrConcurrency] = useState(2);
  const [trBypassCache, setTrBypassCache] = useState(true);
  const [trLengthFilter, setTrLengthFilter] = useState("all");
  const [trPairFilter, setTrPairFilter] = useState("all");

  // Language detection run controls
  const [ldIncludeCodeSwitch, setLdIncludeCodeSwitch] = useState(true);

  // TTS run controls
  const [ttsMaxCases, setTtsMaxCases] = useState(6);

  // STT upload evaluation form
  const [sttFile, setSttFile] = useState(null);
  const [sttReference, setSttReference] = useState("");
  const [sttExpectedLang, setSttExpectedLang] = useState("English");
  const [sttLanguageHint, setSttLanguageHint] = useState("auto");
  const [sttCondition, setSttCondition] = useState("clear");

  // Results search/filter/sort
  const [suiteFilter, setSuiteFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [sortBy, setSortBy] = useState("created_at");
  const [sortDir, setSortDir] = useState("desc");
  const [selectedDetail, setSelectedDetail] = useState(null);

  // Audio playback for TTS human listening review
  const [playingResultId, setPlayingResultId] = useState(null);
  const audioRef = useRef(null);
  const audioUrlRef = useRef("");

  const availableLanguages = useMemo(
    () =>
      (Array.isArray(languages) && languages.length
        ? languages
        : languageOptions
      ).filter((l) => l !== "Auto Detect" && l !== "auto"),
    [languages]
  );

  const availablePairs = useMemo(() => {
    const list = datasets?.translation_cases || [];
    const seen = new Set();
    list.forEach((c) => seen.add(`${c.source_language} -> ${c.target_language}`));
    return Array.from(seen);
  }, [datasets]);

  const stopAudioPreview = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }
    if (audioUrlRef.current) {
      URL.revokeObjectURL(audioUrlRef.current);
      audioUrlRef.current = "";
    }
    setPlayingResultId(null);
  }, []);

  useEffect(() => stopAudioPreview, [stopAudioPreview]);

  const loadEvaluationData = useCallback(async (signal) => {
    setErrorMessage("");
    const [sumRes, dsRes] = await Promise.all([
      evaluationApi.summary(signal),
      evaluationApi.datasets(signal),
    ]);
    if (signal?.aborted) return;
    setSummary(sumRes);
    setDatasets(dsRes);
    setLoading(false);
  }, []);

  const loadFilteredResults = useCallback(
    async (signal) => {
      try {
        const res = await evaluationApi.results(
          {
            suiteType: suiteFilter,
            status: statusFilter,
            search: searchQuery,
            sortBy,
            sortDir,
            limit: 100,
            offset: 0,
          },
          signal
        );
        if (signal?.aborted) return;
        setResults(res.items || []);
        setResultsTotal(res.total || 0);
      } catch (err) {
        if (err?.name !== "AbortError") {
          setErrorMessage(err?.message || "Failed to load evaluation results.");
        }
      }
    },
    [suiteFilter, statusFilter, searchQuery, sortBy, sortDir]
  );

  useEffect(() => {
    const controller = new AbortController();
    Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        loadEvaluationData(controller.signal).catch((err) => {
          if (err?.name !== "AbortError") {
            setErrorMessage(err?.message || "Could not load evaluation dashboard.");
            setLoading(false);
          }
        });
      }
    });
    return () => controller.abort();
  }, [loadEvaluationData]);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      loadFilteredResults(controller.signal);
    }, 220);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [loadFilteredResults]);

  const refreshAll = async () => {
    await Promise.all([loadEvaluationData(), loadFilteredResults()]);
  };

  const handleRunTranslation = async () => {
    setRunningSuite("translation");
    setErrorMessage("");
    setStatusMessage("");
    try {
      const payload = {
        max_cases: Number(trMaxCases) || 10,
        concurrency: Number(trConcurrency) || 2,
        bypass_cache: trBypassCache,
        measure_cache_hit: Boolean(summary?.readiness?.redis_cache_active),
        length_buckets: trLengthFilter === "all" ? null : [trLengthFilter],
        language_pairs: trPairFilter === "all" ? null : [trPairFilter],
      };
      const res = await evaluationApi.runTranslation(payload);
      const s = res.run?.summary || {};
      setStatusMessage(
        `Translation evaluation finished: ${s.completed_cases ?? 0}/${s.total_cases ?? 0} succeeded ` +
          `(Avg BLEU ${fmtScore(s.avg_bleu)}, chrF ${fmtScore(s.avg_chrf)}, TER ${fmtScore(s.avg_ter)}).`
      );
      await refreshAll();
    } catch (err) {
      setErrorMessage(err?.message || "Translation benchmark failed.");
    } finally {
      setRunningSuite("");
    }
  };

  const handleRunLanguageDetection = async () => {
    setRunningSuite("language_detection");
    setErrorMessage("");
    setStatusMessage("");
    try {
      const res = await evaluationApi.runLanguageDetection({
        max_cases: 14,
        include_code_switched: ldIncludeCodeSwitch,
      });
      const s = res.run?.summary || {};
      setStatusMessage(
        `Language detection benchmark finished: ${s.correct_cases ?? 0}/${s.total_cases ?? 0} correct (${s.accuracy_pct ?? 0}%).`
      );
      await refreshAll();
    } catch (err) {
      setErrorMessage(err?.message || "Language detection evaluation failed.");
    } finally {
      setRunningSuite("");
    }
  };

  const handleRunTts = async () => {
    setRunningSuite("tts");
    setErrorMessage("");
    setStatusMessage("");
    try {
      const res = await evaluationApi.runTts({
        max_cases: Number(ttsMaxCases) || 6,
        concurrency: 2,
      });
      const s = res.run?.summary || {};
      setStatusMessage(
        `TTS synthesis evaluation finished: ${s.completed_cases ?? 0}/${s.total_cases ?? 0} generated valid audio.`
      );
      await refreshAll();
    } catch (err) {
      setErrorMessage(err?.message || "TTS benchmark failed.");
    } finally {
      setRunningSuite("");
    }
  };

  const handleRunStt = async (e) => {
    e.preventDefault();
    if (!sttFile || !sttReference.trim()) {
      setErrorMessage("Upload an audio sample and provide its verified reference transcript.");
      return;
    }
    setRunningSuite("stt");
    setErrorMessage("");
    setStatusMessage("");
    try {
      const res = await evaluationApi.runStt({
        file: sttFile,
        referenceTranscript: sttReference.trim(),
        expectedLanguage: sttExpectedLang,
        languageHint: sttLanguageHint,
        condition: sttCondition,
      });
      const item = res.results?.[0];
      if (item?.status === "provider_error") {
        setErrorMessage(item.error_message || "STT provider returned an error.");
      } else {
        setStatusMessage(
          `STT evaluation finished: WER ${fmtScore(item?.wer_score, "", 4)}, CER ${fmtScore(item?.cer_score, "", 4)}.`
        );
      }
      await refreshAll();
    } catch (err) {
      setErrorMessage(err?.message || "STT evaluation could not run.");
    } finally {
      setRunningSuite("");
    }
  };

  const handleInspectResult = async (id) => {
    try {
      const detail = await evaluationApi.getResult(id);
      setSelectedDetail(detail);
    } catch (err) {
      setErrorMessage(err?.message || "Could not load evaluation case detail.");
    }
  };

  const handleDeleteResult = async (id) => {
    try {
      await evaluationApi.deleteResult(id);
      if (selectedDetail?.id === id) setSelectedDetail(null);
      await refreshAll();
    } catch (err) {
      setErrorMessage(err?.message || "Could not delete evaluation result.");
    }
  };

  const handlePlayTtsSample = (row) => {
    if (playingResultId === row.id) {
      stopAudioPreview();
      return;
    }
    const b64 = row.metadata?.audio_base64;
    if (!b64) return;
    stopAudioPreview();
    const blob = base64ToBlob(b64, row.metadata?.mime_type || "audio/mpeg");
    const url = URL.createObjectURL(blob);
    audioUrlRef.current = url;
    const audio = new Audio(url);
    audioRef.current = audio;
    setPlayingResultId(row.id);
    audio.onended = stopAudioPreview;
    audio.onerror = stopAudioPreview;
    audio.play().catch(stopAudioPreview);
  };

  const overview = summary?.overview || {};
  const trMetrics = summary?.translation_metrics || {};
  const sttMetrics = summary?.stt_metrics || {};
  const ldMetrics = summary?.language_detection_metrics || {};
  const ttsMetrics = summary?.tts_metrics || {};
  const latStats = summary?.latency_stats || {};
  const readiness = summary?.readiness || {};

  const translationRows = useMemo(
    () => results.filter((r) => r.suite_type === "translation"),
    [results]
  );
  const sttRows = useMemo(
    () => results.filter((r) => r.suite_type === "stt"),
    [results]
  );
  const ldRows = useMemo(
    () => results.filter((r) => r.suite_type === "language_detection"),
    [results]
  );
  const ttsRows = useMemo(
    () => results.filter((r) => r.suite_type === "tts"),
    [results]
  );

  const maxPairLatency = useMemo(() => {
    const vals = (summary?.language_pair_breakdown || [])
      .map((p) => p.latency?.avg_ms || 0);
    return Math.max(100, ...vals);
  }, [summary]);

  return (
    <div className="workspace-page eval-page">
      <div className="voice-page-header">
        <div className="page-title-block">
          <div className="page-title-icon">
            <BarChart3 />
          </div>
          <div>
            <span className="page-eyebrow">ACCURACY & LATENCY BENCHMARKING</span>
            <h1>Model evaluation</h1>
            <p>
              Measure real translation quality, STT error rates, language detection,
              TTS generation, and latency distributions against verified references.
            </p>
          </div>
        </div>

        <div className="eval-header-actions">
          <span className="preview-chip">
            <Activity size={13} />
            {(readiness.translation_provider || "argos").toUpperCase()} ·{" "}
            {(readiness.stt_provider || "faster_whisper").toUpperCase()}
          </span>
          <button
            type="button"
            className="camera-btn camera-btn-secondary"
            onClick={() => refreshAll()}
            disabled={loading || Boolean(runningSuite)}
          >
            <RefreshCw size={15} className={loading ? "camera-spin" : ""} />
            Refresh
          </button>
        </div>
      </div>

      {/* Honest Methodology Notice */}
      <div className="camera-alert info eval-disclaimer" role="note">
        <AlertTriangle size={18} />
        <div>
          <strong>Automated Metrics Caveat:</strong> BLEU, chrF, TER, and lexical
          cosine similarity measure surface overlap against single reference translations
          and cannot fully judge cultural nuance, idioms, or naturalness. Unrelated
          metrics are displayed separately — never merged into a single percentage. COMET:{" "}
          <code>{trMetrics.comet_available ? "Installed" : "Unavailable (no neural checkpoint)"}</code>.
        </div>
      </div>

      {errorMessage && (
        <div className="camera-alert error" role="alert">
          <XCircle size={17} />
          <span>{errorMessage}</span>
        </div>
      )}

      {statusMessage && (
        <div className="camera-alert info" role="status">
          <CheckCircle2 size={17} />
          <span>{statusMessage}</span>
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="eval-tabs" role="tablist" aria-label="Evaluation sections">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.id}
            className={`eval-tab ${activeTab === tab.id ? "active" : ""}`}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* A. OVERVIEW */}
      {activeTab === "overview" && (
        <div className="eval-section-stack">
          <div className="eval-kpi-grid">
            <div className="eval-kpi-card">
              <span className="eval-kpi-label">Total Evaluated Cases</span>
              <strong>{overview.total_cases ?? 0}</strong>
              <small>
                {overview.completed_cases ?? 0} passed · {overview.failed_cases ?? 0} failed
                ({overview.provider_errors ?? 0} provider errors)
              </small>
            </div>

            <div className="eval-kpi-card">
              <span className="eval-kpi-label">Translation Quality (Separate Metrics)</span>
              <strong>BLEU {fmtScore(trMetrics.avg_bleu)}</strong>
              <small>
                chrF++ {fmtScore(trMetrics.avg_chrf)} · TER {fmtScore(trMetrics.avg_ter)} ·
                Cosine {fmtScore(trMetrics.avg_semantic_similarity, "", 3)}
              </small>
            </div>

            <div className="eval-kpi-card">
              <span className="eval-kpi-label">Speech Recognition (STT)</span>
              <strong>
                {sttMetrics.total ? `WER ${fmtScore(sttMetrics.avg_wer, "", 3)}` : "Not Run"}
              </strong>
              <small>
                {sttMetrics.total
                  ? `CER ${fmtScore(sttMetrics.avg_cer, "", 3)} · Lang ${fmtScore(sttMetrics.language_detection_accuracy_pct, "%")}`
                  : readiness.stt_configured
                    ? "Upload verified audio in Speech tab"
                    : "Requires STT_API_KEY in backend/.env"}
              </small>
            </div>

            <div className="eval-kpi-card">
              <span className="eval-kpi-label">Language Detection</span>
              <strong>
                {ldMetrics.total ? `${fmtScore(ldMetrics.accuracy_pct, "%")}` : "Not Run"}
              </strong>
              <small>
                {ldMetrics.total
                  ? `${ldMetrics.correct}/${ldMetrics.total} correct · Confidence N/A`
                  : "Tests Unicode + Latin disambiguation"}
              </small>
            </div>

            <div className="eval-kpi-card">
              <span className="eval-kpi-label">Response Latency (All Suites)</span>
              <strong>{latStats.avg_ms !== null && latStats.avg_ms !== undefined ? `${latStats.avg_ms} ms` : "—"}</strong>
              <small>
                Median {latStats.median_ms ?? "—"} ms · P95 {latStats.p95_ms ?? "—"} ms ·
                Min {latStats.min_ms ?? "—"} ms · Max {latStats.max_ms ?? "—"} ms
              </small>
            </div>

            <div className="eval-kpi-card">
              <span className="eval-kpi-label">TTS Synthesis</span>
              <strong>
                {ttsMetrics.total ? `${fmtScore(ttsMetrics.generation_success_pct, "%")}` : "Not Run"}
              </strong>
              <small>
                {ttsMetrics.total
                  ? `${ttsMetrics.completed}/${ttsMetrics.total} valid audio · Human review req.`
                  : `Provider: ${(readiness.tts_provider || "edge").toUpperCase()}`}
              </small>
            </div>
          </div>

          <div className="eval-two-col">
            {/* Suite Runners */}
            <div className="panel-card eval-card">
              <div className="panel-header">
                <h3>Run Controlled Benchmarks</h3>
                <span>Rate-safe concurrency</span>
              </div>

              <div className="eval-runner-list">
                <div className="eval-runner-row">
                  <div>
                    <strong>Translation Accuracy & Latency</strong>
                    <p>
                      Tests {datasets?.translation_cases?.length ?? 25} curated sentences across 12
                      supported languages, idioms, technical & long paragraphs.
                    </p>
                  </div>
                  <button
                    type="button"
                    className="camera-btn camera-btn-primary"
                    onClick={handleRunTranslation}
                    disabled={Boolean(runningSuite)}
                  >
                    {runningSuite === "translation" ? (
                      <Loader2 size={15} className="camera-spin" />
                    ) : (
                      <Languages size={15} />
                    )}
                    Run Translation
                  </button>
                </div>

                <div className="eval-runner-row">
                  <div>
                    <strong>Language Detection Benchmark</strong>
                    <p>
                      Tests script detector across all 12 supported languages, Latin script
                      ambiguities, and Hinglish code-switched sentences.
                    </p>
                  </div>
                  <button
                    type="button"
                    className="camera-btn camera-btn-secondary"
                    onClick={handleRunLanguageDetection}
                    disabled={Boolean(runningSuite)}
                  >
                    {runningSuite === "language_detection" ? (
                      <Loader2 size={15} className="camera-spin" />
                    ) : (
                      <Globe2 size={15} />
                    )}
                    Run Lang Detect
                  </button>
                </div>

                <div className="eval-runner-row">
                  <div>
                    <strong>Text-to-Speech (TTS) Audio Validation</strong>
                    <p>
                      Verifies neural voice mapping, MP3 container validity, and synthesis latency
                      across configured voices.
                    </p>
                  </div>
                  <button
                    type="button"
                    className="camera-btn camera-btn-secondary"
                    onClick={handleRunTts}
                    disabled={Boolean(runningSuite)}
                  >
                    {runningSuite === "tts" ? (
                      <Loader2 size={15} className="camera-spin" />
                    ) : (
                      <Volume2 size={15} />
                    )}
                    Run TTS Eval
                  </button>
                </div>
              </div>
            </div>

            {/* Scope & Limitations */}
            <div className="panel-card eval-card">
              <div className="panel-header">
                <h3>Provider Scope & Human Review</h3>
                <span>{readiness.supported_languages_count ?? 12} languages supported</span>
              </div>

              <div className="eval-scope-list">
                <p className="eval-subhead">Untested / Unsupported Directions</p>
                {(summary?.unsupported_language_directions || []).map((item) => (
                  <div key={item.pair} className="eval-unsupported-item">
                    <strong>{item.pair}</strong>
                    <span>{item.reason}</span>
                  </div>
                ))}

                <p className="eval-subhead">Metrics Requiring Human Evaluation</p>
                <ul className="eval-bullets">
                  {(summary?.human_evaluation_required || []).map((note) => (
                    <li key={note}>{note}</li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* B. TRANSLATION BENCHMARK */}
      {activeTab === "translation" && (
        <div className="eval-section-stack">
          <div className="panel-card eval-card">
            <div className="panel-header">
              <h3>Translation Benchmark Controls</h3>
              <span>Provider: {readiness.translation_provider} ({readiness.translation_model})</span>
            </div>

            <div className="eval-controls-grid">
              <label>
                <span>Language Pair</span>
                <select
                  value={trPairFilter}
                  onChange={(e) => setTrPairFilter(e.target.value)}
                >
                  <option value="all">All Supported Pairs ({availablePairs.length})</option>
                  {availablePairs.map((pair) => (
                    <option key={pair} value={pair}>
                      {pair}
                    </option>
                  ))}
                </select>
              </label>

              <label>
                <span>Text Length Bucket</span>
                <select
                  value={trLengthFilter}
                  onChange={(e) => setTrLengthFilter(e.target.value)}
                >
                  <option value="all">All Lengths</option>
                  <option value="short">Short (1–20 words)</option>
                  <option value="medium">Medium (20–100 words)</option>
                  <option value="long">Long (100–500 words)</option>
                </select>
              </label>

              <label>
                <span>Max Cases (1–25)</span>
                <input
                  type="number"
                  min={1}
                  max={25}
                  value={trMaxCases}
                  onChange={(e) => setTrMaxCases(e.target.value)}
                />
              </label>

              <label>
                <span>Concurrency (1–5)</span>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={trConcurrency}
                  onChange={(e) => setTrConcurrency(e.target.value)}
                />
              </label>
            </div>

            <div className="eval-controls-footer">
              <label className="eval-checkbox">
                <input
                  type="checkbox"
                  checked={trBypassCache}
                  onChange={(e) => setTrBypassCache(e.target.checked)}
                />
                <span>Bypass Redis cache to measure cold provider quality & latency</span>
              </label>

              <button
                type="button"
                className="camera-btn camera-btn-primary"
                onClick={handleRunTranslation}
                disabled={Boolean(runningSuite)}
              >
                {runningSuite === "translation" ? (
                  <Loader2 size={15} className="camera-spin" />
                ) : (
                  <Play size={15} />
                )}
                Execute Translation Benchmark
              </button>
            </div>
          </div>

          <div className="panel-card eval-card">
            <div className="panel-header">
              <h3>Translation Results ({translationRows.length})</h3>
              <span>BLEU · chrF · TER (lower better) · Lexical Cosine</span>
            </div>
            <div className="eval-table-wrap">
              <table className="eval-table">
                <thead>
                  <tr>
                    <th>Pair / Category</th>
                    <th>Input & Output Comparison</th>
                    <th>BLEU</th>
                    <th>chrF</th>
                    <th>TER</th>
                    <th>Sim</th>
                    <th>Latency</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {translationRows.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="eval-empty-cell">
                        No translation evaluations run yet. Click &ldquo;Execute Translation Benchmark&rdquo; above.
                      </td>
                    </tr>
                  ) : (
                    translationRows.map((row) => (
                      <tr key={row.id}>
                        <td>
                          <strong>
                            {row.source_language} → {row.target_language}
                          </strong>
                          <small className="eval-subtag">
                            {row.category} · {row.text_length_bucket || "short"}
                          </small>
                        </td>
                        <td className="eval-text-col">
                          <div>
                            <span className="eval-mini-label">IN:</span> {row.input_text}
                          </div>
                          <div>
                            <span className="eval-mini-label">OUT:</span>{" "}
                            {row.predicted_text || row.error_message || "—"}
                          </div>
                          <div>
                            <span className="eval-mini-label">REF:</span> {row.reference_text}
                          </div>
                        </td>
                        <td>{fmtScore(row.bleu_score)}</td>
                        <td>{fmtScore(row.chrf_score)}</td>
                        <td>{fmtScore(row.ter_score)}</td>
                        <td>{fmtScore(row.semantic_similarity, "", 3)}</td>
                        <td>{row.latency_ms ? `${row.latency_ms} ms` : "—"}</td>
                        <td>
                          <span className={`eval-status-pill st-${row.status}`}>
                            {row.status}
                          </span>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* C. SPEECH RECOGNITION (STT) */}
      {activeTab === "stt" && (
        <div className="eval-section-stack">
          {!readiness.stt_configured && (
            <div className="camera-alert error" role="alert">
              <AlertTriangle size={18} />
              <span>
                STT provider is not configured (<code>STT_API_KEY</code> /{" "}
                <code>OPENAI_API_KEY</code> missing in <code>backend/.env</code>). Live STT
                evaluation cannot run without valid credentials — no fake WER/CER scores will be generated.
              </span>
            </div>
          )}

          <form className="panel-card eval-card" onSubmit={handleRunStt}>
            <div className="panel-header">
              <h3>Evaluate Real Audio Sample (STT)</h3>
              <span>
                Provider: {readiness.stt_provider} ({readiness.stt_model})
              </span>
            </div>

            <div className="eval-controls-grid">
              <label>
                <span>Audio Sample (WAV/MP3/WebM/OGG)</span>
                <input
                  type="file"
                  accept="audio/*,.wav,.mp3,.webm,.ogg,.m4a"
                  onChange={(e) => setSttFile(e.target.files?.[0] || null)}
                />
              </label>

              <label>
                <span>Expected Language</span>
                <select
                  value={sttExpectedLang}
                  onChange={(e) => setSttExpectedLang(e.target.value)}
                >
                  {availableLanguages.map((l) => (
                    <option key={l} value={l}>
                      {l}
                    </option>
                  ))}
                </select>
              </label>

              <label>
                <span>Language Hint</span>
                <select
                  value={sttLanguageHint}
                  onChange={(e) => setSttLanguageHint(e.target.value)}
                >
                  <option value="auto">Auto Detect</option>
                  {availableLanguages.map((l) => (
                    <option key={l} value={l}>
                      {l}
                    </option>
                  ))}
                </select>
              </label>

              <label>
                <span>Audio Condition</span>
                <select
                  value={sttCondition}
                  onChange={(e) => setSttCondition(e.target.value)}
                >
                  {(datasets?.stt_conditions || []).map((cond) => (
                    <option key={cond.id} value={cond.id}>
                      {cond.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <label className="eval-full-field">
              <span>Verified Human Reference Transcript</span>
              <textarea
                rows={2}
                placeholder="Type the exact spoken words from the audio sample to compute WER & CER..."
                value={sttReference}
                onChange={(e) => setSttReference(e.target.value)}
              />
            </label>

            <div className="eval-controls-footer">
              <span className="eval-hint">
                Measures exact Word Error Rate (WER), Character Error Rate (CER), detected language, and API latency.
              </span>
              <button
                type="submit"
                className="camera-btn camera-btn-primary"
                disabled={Boolean(runningSuite) || !readiness.stt_configured}
              >
                {runningSuite === "stt" ? (
                  <Loader2 size={15} className="camera-spin" />
                ) : (
                  <Upload size={15} />
                )}
                Run STT Evaluation
              </button>
            </div>
          </form>

          <div className="panel-card eval-card">
            <div className="panel-header">
              <h3>STT Benchmark Results ({sttRows.length})</h3>
              <span>Real audio evaluations only</span>
            </div>
            <div className="eval-table-wrap">
              <table className="eval-table">
                <thead>
                  <tr>
                    <th>Audio & Condition</th>
                    <th>Reference vs Recognized Transcript</th>
                    <th>WER</th>
                    <th>CER</th>
                    <th>Detected Lang</th>
                    <th>Latency</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {sttRows.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="eval-empty-cell">
                        <Mic size={16} /> No STT audio evaluations recorded yet.
                      </td>
                    </tr>
                  ) : (
                    sttRows.map((row) => (
                      <tr key={row.id}>
                        <td>
                          <strong>{row.input_text}</strong>
                          <small className="eval-subtag">{row.category}</small>
                        </td>
                        <td className="eval-text-col">
                          <div>
                            <span className="eval-mini-label">REF:</span> {row.reference_text}
                          </div>
                          <div>
                            <span className="eval-mini-label">HYP:</span>{" "}
                            {row.predicted_text || row.error_message || "—"}
                          </div>
                        </td>
                        <td>{fmtScore(row.wer_score, "", 4)}</td>
                        <td>{fmtScore(row.cer_score, "", 4)}</td>
                        <td>
                          {row.detected_language || "—"}{" "}
                          {row.is_correct !== null && (row.is_correct ? "✓" : `≠ ${row.expected_language}`)}
                        </td>
                        <td>{row.latency_ms ? `${row.latency_ms} ms` : "—"}</td>
                        <td>
                          <span className={`eval-status-pill st-${row.status}`}>{row.status}</span>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* D. LANGUAGE DETECTION */}
      {activeTab === "language-detection" && (
        <div className="eval-section-stack">
          <div className="panel-card eval-card">
            <div className="panel-header">
              <h3>Language Detection Benchmark</h3>
              <span>Evaluates `detect_script_language` (confidence N/A)</span>
            </div>
            <div className="eval-controls-footer">
              <label className="eval-checkbox">
                <input
                  type="checkbox"
                  checked={ldIncludeCodeSwitch}
                  onChange={(e) => setLdIncludeCodeSwitch(e.target.checked)}
                />
                <span>Include multilingual / code-switched sentences (Hinglish & transliterated text)</span>
              </label>

              <button
                type="button"
                className="camera-btn camera-btn-primary"
                onClick={handleRunLanguageDetection}
                disabled={Boolean(runningSuite)}
              >
                {runningSuite === "language_detection" ? (
                  <Loader2 size={15} className="camera-spin" />
                ) : (
                  <Globe2 size={15} />
                )}
                Run Language Detection Test
              </button>
            </div>
          </div>

          <div className="panel-card eval-card">
            <div className="panel-header">
              <h3>Detection Results ({ldRows.length})</h3>
              <span>
                Accuracy: {ldMetrics.total ? `${ldMetrics.accuracy_pct}%` : "—"} (
                {ldMetrics.correct ?? 0}/{ldMetrics.total ?? 0})
              </span>
            </div>
            <div className="eval-table-wrap">
              <table className="eval-table">
                <thead>
                  <tr>
                    <th>Category</th>
                    <th>Input Sample</th>
                    <th>Expected</th>
                    <th>Detected</th>
                    <th>Result</th>
                    <th>Latency</th>
                  </tr>
                </thead>
                <tbody>
                  {ldRows.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="eval-empty-cell">
                        Click &ldquo;Run Language Detection Test&rdquo; to evaluate script detection.
                      </td>
                    </tr>
                  ) : (
                    ldRows.map((row) => (
                      <tr key={row.id}>
                        <td>{row.category}</td>
                        <td className="eval-text-col">{row.input_text}</td>
                        <td>{row.expected_language}</td>
                        <td>{row.detected_language}</td>
                        <td>
                          <span className={`eval-status-pill ${row.is_correct ? "st-passed" : "st-failed"}`}>
                            {row.is_correct ? "Correct" : "Incorrect"}
                          </span>
                        </td>
                        <td>{row.latency_ms !== null ? `${row.latency_ms} ms` : "—"}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* E. TTS & PERFORMANCE ANALYTICS */}
      {activeTab === "tts-perf" && (
        <div className="eval-section-stack">
          <div className="eval-two-col">
            <div className="panel-card eval-card">
              <div className="panel-header">
                <h3>Latency Distribution (ms)</h3>
                <span>Failure rate: {overview.failure_rate_pct ?? 0}%</span>
              </div>

              <div className="eval-bar-list">
                {[
                  { label: "Minimum", val: latStats.min_ms },
                  { label: "Median", val: latStats.median_ms },
                  { label: "Average", val: latStats.avg_ms },
                  { label: "P95", val: latStats.p95_ms },
                  { label: "Maximum", val: latStats.max_ms },
                ].map((stat) => {
                  const maxRef = Math.max(100, latStats.max_ms || 100);
                  const pct = stat.val ? Math.min(100, (stat.val / maxRef) * 100) : 0;
                  return (
                    <div key={stat.label} className="eval-bar-row">
                      <span>{stat.label}</span>
                      <div className="eval-bar-track">
                        <div className="eval-bar-fill" style={{ width: `${pct}%` }} />
                      </div>
                      <strong>{stat.val !== null && stat.val !== undefined ? `${stat.val} ms` : "—"}</strong>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="panel-card eval-card">
              <div className="panel-header">
                <h3>Language-Pair Comparison</h3>
                <span>Avg BLEU & Latency</span>
              </div>
              <div className="eval-bar-list">
                {(summary?.language_pair_breakdown || []).length === 0 ? (
                  <p className="eval-hint">Run Translation Benchmark to populate pair comparisons.</p>
                ) : (
                  summary.language_pair_breakdown.map((p) => {
                    const avgMs = p.latency?.avg_ms || 0;
                    const pct = Math.min(100, (avgMs / maxPairLatency) * 100);
                    return (
                      <div key={p.pair} className="eval-bar-row">
                        <span>{p.pair}</span>
                        <div className="eval-bar-track">
                          <div className="eval-bar-fill eval-bar-purple" style={{ width: `${pct}%` }} />
                        </div>
                        <strong>
                          BLEU {fmtScore(p.avg_bleu)} · {avgMs ? `${avgMs}ms` : "—"}
                        </strong>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </div>

          {/* Length bucket comparison */}
          {(summary?.length_bucket_breakdown || []).length > 0 && (
            <div className="panel-card eval-card">
              <div className="panel-header">
                <h3>Text Length Performance (Short / Medium / Long)</h3>
                <span>Latency & BLEU across input lengths</span>
              </div>
              <div className="eval-kpi-grid">
                {summary.length_bucket_breakdown.map((b) => (
                  <div key={b.bucket} className="eval-kpi-card">
                    <span className="eval-kpi-label">{b.bucket.toUpperCase()} ({b.total} cases)</span>
                    <strong>{b.latency?.avg_ms ?? "—"} ms avg</strong>
                    <small>
                      P95 {b.latency?.p95_ms ?? "—"} ms · BLEU {fmtScore(b.avg_bleu)} · chrF {fmtScore(b.avg_chrf)}
                    </small>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* TTS Evaluation Panel */}
          <div className="panel-card eval-card">
            <div className="panel-header">
              <h3>Text-to-Speech (TTS) Evaluation</h3>
              <span>Requires human review for pronunciation quality</span>
            </div>

            <div className="eval-controls-footer">
              <label className="eval-inline-input">
                <span>Languages to Test (1–12):</span>
                <input
                  type="number"
                  min={1}
                  max={12}
                  value={ttsMaxCases}
                  onChange={(e) => setTtsMaxCases(e.target.value)}
                />
              </label>

              <button
                type="button"
                className="camera-btn camera-btn-primary"
                onClick={handleRunTts}
                disabled={Boolean(runningSuite)}
              >
                {runningSuite === "tts" ? (
                  <Loader2 size={15} className="camera-spin" />
                ) : (
                  <Volume2 size={15} />
                )}
                Evaluate TTS Generation
              </button>
            </div>

            <div className="eval-table-wrap">
              <table className="eval-table">
                <thead>
                  <tr>
                    <th>Language & Voice</th>
                    <th>Input Phrase</th>
                    <th>MP3 Valid</th>
                    <th>Size</th>
                    <th>Latency</th>
                    <th>Human Listening Check</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {ttsRows.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="eval-empty-cell">
                        Click &ldquo;Evaluate TTS Generation&rdquo; to verify speech synthesis & playback.
                      </td>
                    </tr>
                  ) : (
                    ttsRows.map((row) => (
                      <tr key={row.id}>
                        <td>
                          <strong>{row.expected_language}</strong>
                          <small className="eval-subtag">{row.voice_id || "—"}</small>
                        </td>
                        <td className="eval-text-col">{row.input_text}</td>
                        <td>{row.audio_format_valid ? "Valid MP3" : "Invalid"}</td>
                        <td>
                          {row.audio_bytes_count
                            ? `${(row.audio_bytes_count / 1024).toFixed(1)} KB`
                            : "—"}
                        </td>
                        <td>{row.latency_ms ? `${row.latency_ms} ms` : "—"}</td>
                        <td>
                          {row.metadata?.audio_base64 ? (
                            <button
                              type="button"
                              className="camera-btn camera-btn-secondary eval-mini-btn"
                              onClick={() => handlePlayTtsSample(row)}
                            >
                              {playingResultId === row.id ? (
                                <Square size={12} />
                              ) : (
                                <Play size={12} />
                              )}
                              {playingResultId === row.id ? "Stop" : "Listen"}
                            </button>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td>
                          <span className={`eval-status-pill st-${row.status}`}>{row.status}</span>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* F. DETAILED TEST RESULTS */}
      {activeTab === "results" && (
        <div className="eval-section-stack">
          <div className="panel-card eval-card">
            <div className="eval-results-toolbar">
              <div className="eval-search-box">
                <Search size={15} />
                <input
                  type="search"
                  placeholder="Search input, output, reference, or error..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                />
              </div>

              <select value={suiteFilter} onChange={(e) => setSuiteFilter(e.target.value)}>
                <option value="">All Suites</option>
                <option value="translation">Translation</option>
                <option value="stt">Speech Recognition</option>
                <option value="language_detection">Language Detection</option>
                <option value="tts">Text-to-Speech</option>
              </select>

              <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                <option value="">All Statuses</option>
                <option value="passed">Passed</option>
                <option value="failed">Model Failed</option>
                <option value="provider_error">Provider Error</option>
              </select>

              <select
                value={`${sortBy}:${sortDir}`}
                onChange={(e) => {
                  const [col, dir] = e.target.value.split(":");
                  setSortBy(col);
                  setSortDir(dir);
                }}
              >
                <option value="created_at:desc">Newest First</option>
                <option value="bleu_score:desc">Highest BLEU</option>
                <option value="bleu_score:asc">Lowest BLEU</option>
                <option value="chrf_score:desc">Highest chrF</option>
                <option value="ter_score:asc">Lowest TER</option>
                <option value="wer_score:asc">Lowest WER</option>
                <option value="latency_ms:desc">Slowest Latency</option>
              </select>

              <button
                type="button"
                className="camera-btn camera-btn-secondary"
                onClick={() => evaluationApi.downloadExport("csv", suiteFilter)}
                disabled={resultsTotal === 0}
              >
                <FileSpreadsheet size={15} />
                Export CSV
              </button>

              <button
                type="button"
                className="camera-btn camera-btn-secondary"
                onClick={() => evaluationApi.downloadExport("json", suiteFilter)}
                disabled={resultsTotal === 0}
              >
                <Download size={15} />
                Export JSON
              </button>
            </div>

            <div className="eval-table-wrap">
              <table className="eval-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Suite / Category</th>
                    <th>Languages</th>
                    <th>Score Summary</th>
                    <th>Latency</th>
                    <th>Provider / Model</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {results.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="eval-empty-cell">
                        No evaluation results match the current filter.
                      </td>
                    </tr>
                  ) : (
                    results.map((row) => (
                      <tr key={row.id}>
                        <td>#{row.id}</td>
                        <td>
                          <strong>{row.suite_type}</strong>
                          <small className="eval-subtag">{row.category}</small>
                        </td>
                        <td>
                          {row.source_language && row.target_language
                            ? `${row.source_language} → ${row.target_language}`
                            : row.expected_language || "—"}
                        </td>
                        <td>
                          {row.suite_type === "translation" &&
                            `BLEU ${fmtScore(row.bleu_score)} · chrF ${fmtScore(row.chrf_score)} · TER ${fmtScore(row.ter_score)}`}
                          {row.suite_type === "stt" &&
                            `WER ${fmtScore(row.wer_score, "", 4)} · CER ${fmtScore(row.cer_score, "", 4)}`}
                          {row.suite_type === "language_detection" &&
                            `Detected: ${row.detected_language} (${row.is_correct ? "Match" : "Mismatch"})`}
                          {row.suite_type === "tts" &&
                            `${row.voice_id || ""} · ${row.audio_bytes_count || 0}B`}
                        </td>
                        <td>{row.latency_ms !== null ? `${row.latency_ms} ms` : "—"}</td>
                        <td>
                          {row.provider || "—"} ({row.model_version || "v1"})
                        </td>
                        <td>
                          <span className={`eval-status-pill st-${row.status}`}>{row.status}</span>
                        </td>
                        <td className="eval-action-cell">
                          <button
                            type="button"
                            className="icon-btn"
                            title="Inspect test case"
                            aria-label={`Inspect test case ${row.id}`}
                            onClick={() => handleInspectResult(row.id)}
                          >
                            <Eye size={15} />
                          </button>
                          <button
                            type="button"
                            className="icon-btn"
                            title="Delete result"
                            aria-label={`Delete test case ${row.id}`}
                            onClick={() => handleDeleteResult(row.id)}
                          >
                            <Trash2 size={15} />
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* Detail Modal */}
      {selectedDetail && (
        <div className="eval-modal-backdrop" role="dialog" aria-modal="true">
          <div className="panel-card eval-modal-card">
            <div className="panel-header">
              <h3>
                Test Case #{selectedDetail.id} · {selectedDetail.suite_type}
              </h3>
              <button
                type="button"
                className="icon-btn"
                aria-label="Close detail"
                onClick={() => setSelectedDetail(null)}
              >
                <X size={18} />
              </button>
            </div>

            <div className="eval-detail-grid">
              <div>
                <strong>Input:</strong>
                <p>{selectedDetail.input_text || "—"}</p>
              </div>
              <div>
                <strong>Model / Provider Output:</strong>
                <p>{selectedDetail.predicted_text || selectedDetail.error_message || "—"}</p>
              </div>
              <div>
                <strong>Human Verified Reference:</strong>
                <p>{selectedDetail.reference_text || "—"}</p>
              </div>
              <div className="eval-detail-meta">
                <span>Provider: {selectedDetail.provider} ({selectedDetail.model_version})</span>
                <span>Latency: {selectedDetail.latency_ms} ms</span>
                <span>Status: {selectedDetail.status}</span>
                <span>Recorded: {new Date(selectedDetail.created_at).toLocaleString()}</span>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
