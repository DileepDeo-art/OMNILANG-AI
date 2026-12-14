import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, Mic, Square, X } from "lucide-react";

import {
  formatDuration,
  getAudioFileExtension,
  getBestAudioMimeType,
  getMicrophoneErrorMessage,
  isMicrophoneSupported,
  isSecureAudioContext,
  stopMediaStream,
} from "../../utils/audio";
import AudioWaveform from "./AudioWaveform";

export default function VoiceRecorder({
  maxDurationSeconds = 180,
  isProcessing = false,
  onRecordingComplete,
  onError,
  disabled = false,
}) {
  const mediaRecorderRef = useRef(null);
  const streamRef = useRef(null);
  const chunksRef = useRef([]);
  const timerRef = useRef(null);
  const cancelledRef = useRef(false);

  const [status, setStatus] = useState("idle"); // idle | requesting | recording
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [activeStream, setActiveStream] = useState(null);

  const cleanupRecordingResources = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    stopMediaStream(streamRef.current);
    streamRef.current = null;
    setActiveStream(null);
    mediaRecorderRef.current = null;
  }, []);

  useEffect(() => {
    return () => {
      cancelledRef.current = true;
      try {
        if (mediaRecorderRef.current?.state === "recording") {
          mediaRecorderRef.current.stop();
        }
      } catch {
        // Ignore teardown error
      }
      cleanupRecordingResources();
    };
  }, [cleanupRecordingResources]);

  const stopRecording = useCallback(() => {
    const recorder = mediaRecorderRef.current;
    if (recorder && recorder.state === "recording") {
      cancelledRef.current = false;
      recorder.stop();
    }
  }, []);

  const cancelRecording = useCallback(() => {
    cancelledRef.current = true;
    const recorder = mediaRecorderRef.current;
    if (recorder && recorder.state === "recording") {
      recorder.stop();
    } else {
      cleanupRecordingResources();
      setStatus("idle");
      setElapsedSeconds(0);
    }
  }, [cleanupRecordingResources]);

  const startRecording = async () => {
    if (status !== "idle" || isProcessing || disabled) return;
    onError?.("");

    if (!isSecureAudioContext()) {
      onError?.(
        "Microphone access requires HTTPS (or localhost). Open OMNILANG over HTTPS to record."
      );
      return;
    }

    if (!isMicrophoneSupported()) {
      onError?.(
        "Audio recording (MediaDevices / MediaRecorder) is not supported in this browser."
      );
      return;
    }

    setStatus("requesting");
    cancelledRef.current = false;
    chunksRef.current = [];

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
        video: false,
      });

      streamRef.current = stream;
      setActiveStream(stream);

      const mimeType = getBestAudioMimeType();
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);

      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          chunksRef.current.push(event.data);
        }
      };

      recorder.onstop = () => {
        const wasCancelled = cancelledRef.current;
        const finalMime = recorder.mimeType || mimeType || "audio/webm";
        const recordedChunks = [...chunksRef.current];
        chunksRef.current = [];

        cleanupRecordingResources();
        setStatus("idle");

        if (wasCancelled) {
          setElapsedSeconds(0);
          return;
        }

        const blob = new Blob(recordedChunks, { type: finalMime });
        if (!blob.size) {
          onError?.("Empty recording captured. Please speak and try again.");
          return;
        }

        const ext = getAudioFileExtension(finalMime);
        const file = new File([blob], `voice-recording.${ext}`, {
          type: finalMime,
        });
        onRecordingComplete?.(file);
      };

      recorder.onerror = () => {
        cleanupRecordingResources();
        setStatus("idle");
        onError?.("Microphone recording encountered an error.");
      };

      recorder.start(250);
      setElapsedSeconds(0);
      setStatus("recording");

      const startedAt = Date.now();
      timerRef.current = setInterval(() => {
        const secs = Math.floor((Date.now() - startedAt) / 1000);
        setElapsedSeconds(secs);
        if (secs >= maxDurationSeconds) {
          stopRecording();
        }
      }, 250);
    } catch (error) {
      cleanupRecordingResources();
      setStatus("idle");
      onError?.(getMicrophoneErrorMessage(error));
    }
  };

  return (
    <div className="voice-recorder-card">
      <div className="voice-recorder-top">
        <span className="camera-status-pill">
          <span
            className={`camera-status-dot ${
              status === "recording" ? "live" : ""
            }`}
          />
          {isProcessing
            ? "PROCESSING AUDIO"
            : status === "recording"
              ? "RECORDING LIVE"
              : status === "requesting"
                ? "REQUESTING MIC..."
                : "MICROPHONE READY"}
        </span>

        <span className="voice-timer">
          {formatDuration(elapsedSeconds)} / {formatDuration(maxDurationSeconds)}
        </span>
      </div>

      <AudioWaveform
        stream={activeStream}
        active={status === "recording"}
        mode={
          isProcessing
            ? "processing"
            : status === "recording"
              ? "recording"
              : "idle"
        }
      />

      <div className="voice-recorder-actions">
        {status !== "recording" ? (
          <button
            type="button"
            className="camera-btn camera-btn-primary voice-mic-btn"
            onClick={startRecording}
            disabled={status === "requesting" || isProcessing || disabled}
          >
            {isProcessing || status === "requesting" ? (
              <Loader2 size={18} className="camera-spin" />
            ) : (
              <Mic size={18} />
            )}
            {isProcessing
              ? "Processing speech..."
              : status === "requesting"
                ? "Allow Microphone..."
                : "Start Recording"}
          </button>
        ) : (
          <>
            <button
              type="button"
              className="camera-btn camera-btn-accent"
              onClick={stopRecording}
            >
              <Square size={15} />
              Stop & Translate
            </button>

            <button
              type="button"
              className="camera-btn camera-btn-danger"
              onClick={cancelRecording}
            >
              <X size={16} />
              Cancel
            </button>
          </>
        )}
      </div>
    </div>
  );
}
