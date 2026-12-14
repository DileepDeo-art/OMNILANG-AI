import { useMemo } from "react";
import { Loader2, Mic, Play, Volume2 } from "lucide-react";
import { languageOptions } from "../../utils/translation";

export default function SpeakerCard({
  speakerName,
  side, // "a" | "b"
  languages = languageOptions,
  language,
  setLanguage,
  voices = [],
  selectedVoice,
  setSelectedVoice,
  isActiveSpeaker = false,
  isSessionActive = false,
  isPaused = false,
  isProcessing = false,
  latestMessage = null,
  onSelectSpeaker,
  onPlayAudio,
}) {
  const concreteLanguages = useMemo(
    () => languages.filter((item) => item !== "Auto Detect"),
    [languages]
  );

  const availableVoices = useMemo(
    () => voices.filter((voice) => voice.language === language),
    [language, voices]
  );

  return (
    <div
      className={`speaker-card speaker-card-${side} ${
        isActiveSpeaker && isSessionActive ? "speaker-active" : ""
      }`}
    >
      <div className="speaker-card-head">
        <div className="speaker-badge-wrap">
          <span className={`speaker-dot speaker-dot-${side}`} />
          <div>
            <strong>{speakerName}</strong>
            <small>
              {isSessionActive
                ? isPaused
                  ? "Microphone paused"
                  : isActiveSpeaker
                    ? isProcessing
                      ? "Processing speech..."
                      : "Microphone active"
                    : "Listening standby"
                : "Ready"}
            </small>
          </div>
        </div>

        <button
          type="button"
          className={`camera-btn ${
            isActiveSpeaker && isSessionActive
              ? "camera-btn-accent"
              : "camera-btn-secondary"
          } speaker-turn-btn`}
          onClick={onSelectSpeaker}
          disabled={!isSessionActive || isPaused}
        >
          {isProcessing && isActiveSpeaker ? (
            <Loader2 size={14} className="camera-spin" />
          ) : (
            <Mic size={14} />
          )}
          {isActiveSpeaker && isSessionActive
            ? "Speaking Now"
            : `Speak as ${side.toUpperCase()}`}
        </button>
      </div>

      <div className="speaker-selectors">
        <div className="language-select">
          <label>LANGUAGE</label>
          <select
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            disabled={isSessionActive}
          >
            {concreteLanguages.map((lang) => (
              <option key={lang}>{lang}</option>
            ))}
          </select>
        </div>

        {availableVoices.length > 0 && (
          <div className="language-select">
            <label>VOICE</label>
            <select
              value={selectedVoice}
              onChange={(e) => setSelectedVoice(e.target.value)}
            >
              {availableVoices.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      <div className="speaker-bubble-box">
        <span className="speaker-box-label">LIVE TRANSCRIPTION ({language})</span>
        <p className="speaker-box-text">
          {latestMessage?.original_text ||
            `Spoken ${language} from ${speakerName} will appear here...`}
        </p>
      </div>

      <div className="speaker-bubble-box speaker-bubble-translated">
        <div className="speaker-box-head">
          <span className="speaker-box-label">
            TRANSLATED MESSAGE
            {latestMessage?.target_language
              ? ` (${latestMessage.target_language})`
              : ""}
          </span>

          {latestMessage?.audioUrl && (
            <button
              type="button"
              className="speaker-play-btn"
              onClick={() => onPlayAudio?.(latestMessage.audioUrl)}
              title="Play translated audio"
            >
              <Play size={13} />
              Play
            </button>
          )}
        </div>

        <p className="speaker-box-text">
          {latestMessage?.translated_text ||
            "Translated response will appear here..."}
        </p>

        {latestMessage?.total_latency_ms != null && (
          <small className="speaker-latency">
            <Volume2 size={11} /> {latestMessage.total_latency_ms} ms
          </small>
        )}
      </div>
    </div>
  );
}
