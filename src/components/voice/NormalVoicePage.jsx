import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, Mic, Sparkles, Trash2 } from "lucide-react";

import { voiceApi } from "../../services/api";
import { base64ToBlob } from "../../utils/audio";
import { languageOptions } from "../../utils/translation";
import TranscriptionPanel from "./TranscriptionPanel";
import TranslatedSpeechPlayer from "./TranslatedSpeechPlayer";
import VoiceLanguageSelector from "./VoiceLanguageSelector";
import VoiceRecorder from "./VoiceRecorder";
import VoiceSessionHistory from "./VoiceSessionHistory";

export default function NormalVoicePage({
  languages = languageOptions,
  sourceLanguage,
  setSourceLanguage,
  targetLanguage,
  setTargetLanguage,
  onSaveHistory,
}) {
  const [voicesCatalog, setVoicesCatalog] = useState({
    sttProvider: "openai",
    sttConfigured: false,
    ttsProvider: "edge",
    ttsConfigured: true,
    maxRecordingDurationSeconds: 180,
    voices: [],
  });
  const [selectedVoice, setSelectedVoice] = useState("");

  const [isProcessing, setIsProcessing] = useState(false);
  const [isSynthesizing, setIsSynthesizing] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [ttsError, setTtsError] = useState("");

  const [originalText, setOriginalText] = useState("");
  const [translatedText, setTranslatedText] = useState("");
  const [detectedLanguage, setDetectedLanguage] = useState(null);
  const [metrics, setMetrics] = useState(null);

  const [outputAudioUrl, setOutputAudioUrl] = useState("");
  const [recordedAudioUrl, setRecordedAudioUrl] = useState("");
  const [activeVoiceId, setActiveVoiceId] = useState("");

  const [sessions, setSessions] = useState([]);
  const [sessionsLoading, setSessionsLoading] = useState(true);

  const outputUrlRef = useRef("");
  const recordedUrlRef = useRef("");

  const setManagedOutputUrl = useCallback((nextUrl) => {
    if (outputUrlRef.current) {
      URL.revokeObjectURL(outputUrlRef.current);
    }
    outputUrlRef.current = nextUrl;
    setOutputAudioUrl(nextUrl);
  }, []);

  const setManagedRecordedUrl = useCallback((nextUrl) => {
    if (recordedUrlRef.current) {
      URL.revokeObjectURL(recordedUrlRef.current);
    }
    recordedUrlRef.current = nextUrl;
    setRecordedAudioUrl(nextUrl);
  }, []);

  useEffect(() => {
    return () => {
      if (outputUrlRef.current) URL.revokeObjectURL(outputUrlRef.current);
      if (recordedUrlRef.current) URL.revokeObjectURL(recordedUrlRef.current);
    };
  }, []);

  const loadVoiceData = useCallback(async (signal) => {
    const [catalogRes, sessionsRes] = await Promise.allSettled([
      voiceApi.listVoices(signal),
      voiceApi.listSessions({ limit: 20, offset: 0 }, signal),
    ]);

    if (signal?.aborted) return;

    if (catalogRes.status === "fulfilled") {
      const data = catalogRes.value;
      setVoicesCatalog({
        sttProvider: data.stt_provider,
        sttConfigured: Boolean(data.stt_configured),
        ttsProvider: data.tts_provider,
        ttsConfigured: Boolean(data.tts_configured),
        maxRecordingDurationSeconds: data.max_recording_duration_seconds || 180,
        voices: data.voices || [],
      });
    }

    if (sessionsRes.status === "fulfilled") {
      setSessions(sessionsRes.value.items || []);
    }
    setSessionsLoading(false);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        loadVoiceData(controller.signal);
      }
    });
    return () => controller.abort();
  }, [loadVoiceData]);

  // Derive effective voice cleanly for targetLanguage
  const voicesForTarget = useMemo(
    () =>
      voicesCatalog.voices.filter((voice) => voice.language === targetLanguage),
    [targetLanguage, voicesCatalog.voices]
  );

  const effectiveVoice = voicesForTarget.some((v) => v.id === selectedVoice)
    ? selectedVoice
    : voicesForTarget[0]?.id || "";

  const handleRecordingComplete = async (audioFile) => {
    setErrorMessage("");
    setTtsError("");
    setIsProcessing(true);

    // Preserve user's recorded audio locally even if backend fails
    const localRecordingUrl = URL.createObjectURL(audioFile);
    setManagedRecordedUrl(localRecordingUrl);

    const normalizedSource =
      sourceLanguage === "Auto Detect" ? "auto" : sourceLanguage;

    try {
      const res = await voiceApi.process(audioFile, {
        sourceLanguage: normalizedSource,
        targetLanguage,
        voice: effectiveVoice,
        saveToHistory: true,
      });

      setOriginalText(res.original_text);
      setTranslatedText(res.translated_text);
      setDetectedLanguage(res.detected_language || null);
      setActiveVoiceId(res.voice_id || effectiveVoice);
      setTtsError(res.tts_error || "");
      setMetrics({
        sttProvider: res.stt_provider,
        translationProvider: res.translation_provider,
        ttsProvider: res.tts_provider,
        cacheHit: res.cache_hit,
        sttLatencyMs: res.stt_latency_ms,
        translationLatencyMs: res.translation_latency_ms,
        ttsLatencyMs: res.tts_latency_ms,
        totalLatencyMs: res.total_latency_ms,
      });

      if (res.audio_base64) {
        const blob = base64ToBlob(
          res.audio_base64,
          res.audio_mime_type || "audio/mpeg"
        );
        setManagedOutputUrl(URL.createObjectURL(blob));
      } else {
        setManagedOutputUrl("");
      }

      if (res.history_id) {
        onSaveHistory?.({
          id: res.history_id,
          source_language: res.source_language,
          target_language: res.target_language,
          detected_language: res.detected_language,
          source_text: res.original_text,
          translated_text: res.translated_text,
          provider: res.translation_provider,
          source_type: "voice",
          created_at: new Date().toISOString(),
        });
      }

      loadVoiceData();
    } catch (err) {
      // Preserve transcription if STT succeeded before translation failed
      const detailObj = err?.data?.detail;
      if (detailObj && typeof detailObj === "object" && detailObj.original_text) {
        setOriginalText(detailObj.original_text);
        setDetectedLanguage(detailObj.detected_language || null);
        setMetrics({
          sttProvider: detailObj.stt_provider,
          sttLatencyMs: detailObj.stt_latency_ms,
        });
      }
      setErrorMessage(err?.message || "Voice translation failed.");
    } finally {
      setIsProcessing(false);
    }
  };

  const handleSynthesizeOnly = async (textToSpeak, lang) => {
    const clean = (textToSpeak || "").trim();
    if (!clean) return;
    setIsSynthesizing(true);
    setTtsError("");
    try {
      const tts = await voiceApi.speak({
        text: clean,
        language: lang,
        voice: effectiveVoice,
        responseFormat: "json",
      });
      const blob = base64ToBlob(tts.audio_base64, tts.mime_type || "audio/mpeg");
      setManagedOutputUrl(URL.createObjectURL(blob));
      setActiveVoiceId(tts.voice_id);
      setMetrics((prev) => ({
        ...(prev || {}),
        ttsProvider: tts.tts_provider,
        ttsLatencyMs: tts.tts_latency_ms,
      }));
    } catch (err) {
      setTtsError(err?.message || "Failed to generate speech audio.");
    } finally {
      setIsSynthesizing(false);
    }
  };

  const handleTranslateTextRetry = async (textValue) => {
    const clean = (textValue || "").trim();
    if (!clean) return;

    setIsProcessing(true);
    setErrorMessage("");
    setTtsError("");
    const normalizedSource =
      sourceLanguage === "Auto Detect" ? "auto" : sourceLanguage;

    try {
      const tr = await voiceApi.translate({
        text: clean,
        source_language: normalizedSource,
        target_language: targetLanguage,
        save_to_history: true,
      });

      setTranslatedText(tr.translated_text);
      setDetectedLanguage(tr.detected_language || null);
      setMetrics((prev) => ({
        ...(prev || {}),
        translationProvider: tr.provider,
        cacheHit: tr.cache_hit,
        translationLatencyMs: tr.translation_latency_ms,
      }));

      if (tr.history_id) {
        onSaveHistory?.({
          id: tr.history_id,
          source_language: tr.source_language,
          target_language: tr.target_language,
          detected_language: tr.detected_language,
          source_text: tr.source_text,
          translated_text: tr.translated_text,
          provider: tr.provider,
          source_type: "voice",
          created_at: new Date().toISOString(),
        });
      }

      await handleSynthesizeOnly(tr.translated_text, targetLanguage);
    } catch (err) {
      setErrorMessage(err?.message || "Translation failed.");
    } finally {
      setIsProcessing(false);
    }
  };

  const clearConversation = () => {
    setOriginalText("");
    setTranslatedText("");
    setDetectedLanguage(null);
    setMetrics(null);
    setErrorMessage("");
    setTtsError("");
    setManagedOutputUrl("");
    setManagedRecordedUrl("");
  };

  const handleDeleteSession = async (sessionId) => {
    try {
      await voiceApi.deleteSession(sessionId);
      setSessions((prev) => prev.filter((item) => item.id !== sessionId));
    } catch (err) {
      setErrorMessage(err?.message || "Could not delete voice session.");
    }
  };

  const handleClearSessions = async () => {
    try {
      await voiceApi.clearSessions();
      setSessions([]);
    } catch (err) {
      setErrorMessage(err?.message || "Could not clear voice sessions.");
    }
  };

  return (
    <div className="workspace-page voice-page">
      <div className="voice-page-header">
        <div className="page-title-block">
          <div className="page-title-icon">
            <Mic />
          </div>

          <div>
            <span className="page-eyebrow">VOICE INTELLIGENCE</span>
            <h1>Normal voice translation</h1>
            <p>
              Record your voice, transcribe with Whisper-compatible STT,
              translate accurately, and listen to natural neural speech.
            </p>
          </div>
        </div>

        <button
          type="button"
          className="secondary-action"
          onClick={clearConversation}
        >
          <Trash2 size={15} />
          Clear conversation
        </button>
      </div>

      {!voicesCatalog.sttConfigured && (
        <div className="camera-alert info" role="status">
          <Sparkles size={16} />
          <span>
            STT provider ({voicesCatalog.sttProvider}) requires{" "}
            <code>STT_API_KEY</code> (or <code>OPENAI_API_KEY</code> / local{" "}
            <code>STT_BASE_URL</code>) in <code>backend/.env</code> for speech
            recognition. Neural TTS ({voicesCatalog.ttsProvider}) and text-to-voice
            translation are active now.
          </span>
        </div>
      )}

      <VoiceLanguageSelector
        languages={languages}
        sourceLanguage={sourceLanguage}
        setSourceLanguage={setSourceLanguage}
        targetLanguage={targetLanguage}
        setTargetLanguage={setTargetLanguage}
        voices={voicesCatalog.voices}
        selectedVoice={effectiveVoice}
        setSelectedVoice={setSelectedVoice}
        disabled={isProcessing}
      />

      <VoiceRecorder
        maxDurationSeconds={voicesCatalog.maxRecordingDurationSeconds}
        isProcessing={isProcessing}
        onRecordingComplete={handleRecordingComplete}
        onError={setErrorMessage}
      />

      {recordedAudioUrl && (
        <div className="voice-original-audio-bar">
          <span>Recorded audio preserved:</span>
          <audio controls src={recordedAudioUrl} />
        </div>
      )}

      {errorMessage && (
        <div className="camera-alert error" role="alert">
          <AlertCircle size={16} />
          <span>{errorMessage}</span>
        </div>
      )}

      <TranscriptionPanel
        originalText={originalText}
        setOriginalText={setOriginalText}
        translatedText={translatedText}
        sourceLanguage={sourceLanguage}
        targetLanguage={targetLanguage}
        detectedLanguage={detectedLanguage}
        metrics={metrics}
        isProcessing={isProcessing}
        error={errorMessage}
        onRetryTranslation={handleTranslateTextRetry}
      />

      <TranslatedSpeechPlayer
        audioUrl={outputAudioUrl}
        translatedText={translatedText}
        targetLanguage={targetLanguage}
        voiceId={activeVoiceId || effectiveVoice}
        ttsProvider={metrics?.ttsProvider || voicesCatalog.ttsProvider}
        ttsError={ttsError}
        isSynthesizing={isSynthesizing}
        onRegenerateSpeech={() =>
          handleSynthesizeOnly(translatedText, targetLanguage)
        }
      />

      <VoiceSessionHistory
        sessions={sessions}
        loading={sessionsLoading}
        onDeleteSession={handleDeleteSession}
        onClearSessions={handleClearSessions}
      />
    </div>
  );
}
