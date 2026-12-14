import { useState } from "react";
import {
  Check,
  Copy,
  Globe2,
  Loader2,
  RefreshCw,
  Sparkles,
  Zap,
} from "lucide-react";

export default function TranscriptionPanel({
  originalText,
  setOriginalText,
  translatedText,
  sourceLanguage,
  targetLanguage,
  detectedLanguage,
  metrics,
  isProcessing = false,
  error = "",
  onRetryTranslation,
}) {
  const [copiedSource, setCopiedSource] = useState(false);
  const [copiedTarget, setCopiedTarget] = useState(false);

  const copyText = async (value, which) => {
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      if (which === "source") {
        setCopiedSource(true);
        setTimeout(() => setCopiedSource(false), 1800);
      } else {
        setCopiedTarget(true);
        setTimeout(() => setCopiedTarget(false), 1800);
      }
    } catch {
      // Ignore clipboard permission denial
    }
  };

  return (
    <div className="voice-panels-wrap">
      <div className="translation-panels">
        <div className="translation-panel">
          <div className="editor-heading">
            <span>Original transcription</span>
            <span>
              {metrics?.sttProvider
                ? `STT: ${metrics.sttProvider.toUpperCase()}`
                : `${originalText.length} characters`}
            </span>
          </div>

          <textarea
            value={originalText}
            onChange={(e) => setOriginalText?.(e.target.value)}
            placeholder="Your spoken transcription will appear here..."
            rows={5}
          />

          <div className="editor-footer">
            <span>
              <Globe2 size={14} />
              {detectedLanguage
                ? `Detected: ${detectedLanguage}`
                : sourceLanguage}
            </span>

            <div className="camera-panel-footer-actions">
              {originalText.trim() && onRetryTranslation && (
                <button
                  type="button"
                  onClick={() => onRetryTranslation(originalText)}
                  disabled={isProcessing}
                >
                  <RefreshCw size={14} />
                  Translate text
                </button>
              )}

              <button
                type="button"
                onClick={() => copyText(originalText, "source")}
                disabled={!originalText.trim()}
              >
                {copiedSource ? <Check size={15} /> : <Copy size={15} />}
                {copiedSource ? "Copied" : "Copy"}
              </button>
            </div>
          </div>
        </div>

        <div className="translation-panel result-panel">
          <div className="editor-heading">
            <span>Translated text</span>
            <span className="ai-label">
              <Sparkles size={13} />
              {metrics?.translationProvider
                ? `${metrics.translationProvider.toUpperCase()}${
                    metrics.cacheHit ? " · CACHE" : ""
                  }`
                : "OMNILANG AI"}
            </span>
          </div>

          <div className="translation-result">
            {isProcessing ? (
              <span className="camera-translating-state">
                <Loader2 size={16} className="camera-spin" />
                Processing voice pipeline...
              </span>
            ) : error && !translatedText ? (
              <div className="camera-demo-notice">
                <strong>Processing Notice</strong>
                <p>{error}</p>
              </div>
            ) : (
              translatedText || "Translated speech text will appear here..."
            )}
          </div>

          <div className="editor-footer">
            <span>
              <Globe2 size={14} />
              {targetLanguage}
            </span>

            <button
              type="button"
              onClick={() => copyText(translatedText, "target")}
              disabled={!translatedText.trim()}
            >
              {copiedTarget ? <Check size={15} /> : <Copy size={15} />}
              {copiedTarget ? "Copied" : "Copy"}
            </button>
          </div>
        </div>
      </div>

      {metrics && (
        <div className="voice-metrics-bar">
          {metrics.sttLatencyMs != null && (
            <span>
              <Zap size={12} /> STT: {metrics.sttLatencyMs} ms
            </span>
          )}
          {metrics.translationLatencyMs != null && (
            <span>
              Translation: {metrics.translationLatencyMs} ms
              {metrics.cacheHit ? " (cache hit)" : ""}
            </span>
          )}
          {metrics.ttsLatencyMs != null && (
            <span>TTS: {metrics.ttsLatencyMs} ms</span>
          )}
          {metrics.totalLatencyMs != null && (
            <strong>Total: {metrics.totalLatencyMs} ms</strong>
          )}
        </div>
      )}
    </div>
  );
}
