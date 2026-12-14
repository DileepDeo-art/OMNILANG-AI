import { useEffect, useRef, useState } from "react";
import {
  Download,
  Loader2,
  Pause,
  Play,
  Volume2,
  VolumeX,
} from "lucide-react";

import { formatDuration } from "../../utils/audio";

export default function TranslatedSpeechPlayer({
  audioUrl,
  translatedText,
  targetLanguage,
  voiceId,
  ttsProvider,
  ttsError = "",
  isSynthesizing = false,
  onRegenerateSpeech,
}) {
  const audioRef = useRef(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;

    const onPlay = () => setIsPlaying(true);
    const onPause = () => setIsPlaying(false);
    const onEnded = () => {
      setIsPlaying(false);
      setCurrentTime(0);
    };
    const onTimeUpdate = () => setCurrentTime(audio.currentTime || 0);
    const onLoadedMetadata = () => setDuration(audio.duration || 0);

    audio.addEventListener("play", onPlay);
    audio.addEventListener("pause", onPause);
    audio.addEventListener("ended", onEnded);
    audio.addEventListener("timeupdate", onTimeUpdate);
    audio.addEventListener("loadedmetadata", onLoadedMetadata);

    return () => {
      audio.removeEventListener("play", onPlay);
      audio.removeEventListener("pause", onPause);
      audio.removeEventListener("ended", onEnded);
      audio.removeEventListener("timeupdate", onTimeUpdate);
      audio.removeEventListener("loadedmetadata", onLoadedMetadata);
    };
  }, [audioUrl]);

  const togglePlay = async () => {
    const audio = audioRef.current;
    if (!audio || !audioUrl) return;
    if (isPlaying) {
      audio.pause();
    } else {
      try {
        await audio.play();
      } catch {
        setIsPlaying(false);
      }
    }
  };

  const toggleMute = () => {
    const audio = audioRef.current;
    const next = !isMuted;
    setIsMuted(next);
    if (audio) {
      audio.muted = next;
    }
  };

  const progressPct =
    duration > 0 ? Math.min(100, Math.round((currentTime / duration) * 100)) : 0;

  return (
    <div className="voice-player-card">
      <div className="voice-player-header">
        <div>
          <span className="page-eyebrow">TRANSLATED SPEECH OUTPUT</span>
          <strong>
            {voiceId
              ? `${targetLanguage} · ${voiceId}`
              : `${targetLanguage} Neural Voice`}
          </strong>
        </div>

        {ttsProvider && (
          <span className="preview-chip">TTS: {ttsProvider.toUpperCase()}</span>
        )}
      </div>

      {audioUrl && <audio ref={audioRef} src={audioUrl} preload="metadata" />}

      <div className="voice-player-controls">
        <button
          type="button"
          className="camera-btn camera-btn-primary"
          onClick={togglePlay}
          disabled={!audioUrl || isSynthesizing}
        >
          {isPlaying ? <Pause size={16} /> : <Play size={16} />}
          {isPlaying ? "Pause Audio" : currentTime > 0 ? "Resume Audio" : "Play Translated Audio"}
        </button>

        <button
          type="button"
          className="camera-btn camera-btn-secondary"
          onClick={toggleMute}
          disabled={!audioUrl}
          aria-label={isMuted ? "Unmute output" : "Mute output"}
        >
          {isMuted ? <VolumeX size={16} /> : <Volume2 size={16} />}
          {isMuted ? "Unmute" : "Mute"}
        </button>

        {audioUrl && (
          <a
            href={audioUrl}
            download={`omnilang-${targetLanguage.toLowerCase()}.mp3`}
            className="camera-btn camera-btn-secondary voice-download-link"
          >
            <Download size={16} />
            Download MP3
          </a>
        )}

        {translatedText.trim() && onRegenerateSpeech && (
          <button
            type="button"
            className="camera-btn camera-btn-ghost"
            onClick={onRegenerateSpeech}
            disabled={isSynthesizing}
          >
            {isSynthesizing ? (
              <Loader2 size={15} className="camera-spin" />
            ) : (
              <Volume2 size={15} />
            )}
            {audioUrl ? "Re-synthesize" : "Generate Speech"}
          </button>
        )}
      </div>

      <div className="voice-player-progress">
        <div className="voice-player-track">
          <div
            className="voice-player-fill"
            style={{ width: `${progressPct}%` }}
          />
        </div>
        <span>
          {formatDuration(currentTime)} / {formatDuration(duration)}
        </span>
      </div>

      {ttsError && (
        <div className="camera-alert error" role="alert">
          <span>{ttsError}</span>
        </div>
      )}
    </div>
  );
}
