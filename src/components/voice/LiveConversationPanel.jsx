import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  MessagesSquare,
  Pause,
  Play,
  Radio,
  Square,
  Trash2,
  Volume2,
  VolumeX,
  Wifi,
  WifiOff,
} from "lucide-react";

import { buildVoiceWebSocketUrl, voiceApi } from "../../services/api";
import {
  base64ToBlob,
  blobToBase64,
  formatDuration,
  getBestAudioMimeType,
  getMicrophoneErrorMessage,
  isMicrophoneSupported,
  isSecureAudioContext,
  stopMediaStream,
} from "../../utils/audio";
import { languageOptions } from "../../utils/translation";
import SpeakerCard from "./SpeakerCard";
import VoiceSessionHistory from "./VoiceSessionHistory";

const CHUNK_DURATION_MS = 4000;
const SILENCE_RMS_THRESHOLD = 0.008;

export default function LiveConversationPanel({
  languages = languageOptions,
  onSaveHistory,
}) {
  const [speakerALang, setSpeakerALang] = useState("English");
  const [speakerBLang, setSpeakerBLang] = useState("Hindi");
  const [voiceA, setVoiceA] = useState("");
  const [voiceB, setVoiceB] = useState("");
  const [voices, setVoices] = useState([]);
  const [sttConfigured, setSttConfigured] = useState(false);

  const [activeSpeaker, setActiveSpeaker] = useState("A"); // "A" | "B"
  const [sessionState, setSessionState] = useState("idle"); // idle | connecting | active | paused
  const [wsStatus, setWsStatus] = useState("disconnected"); // disconnected | connecting | connected | reconnecting
  const [micPermission, setMicPermission] = useState("prompt"); // prompt | granted | denied | unsupported

  const [autoPlay, setAutoPlay] = useState(true);
  const [muted, setMuted] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [pendingChunks, setPendingChunks] = useState(0);
  const isProcessingChunk = pendingChunks > 0;
  const [errorMessage, setErrorMessage] = useState("");

  const [transcripts, setTranscripts] = useState([]);
  const [latestA, setLatestA] = useState(null);
  const [latestB, setLatestB] = useState(null);

  const [sessions, setSessions] = useState([]);
  const [sessionsLoading, setSessionsLoading] = useState(true);

  const sessionIdRef = useRef(null);
  const wsRef = useRef(null);
  const streamRef = useRef(null);
  const recorderRef = useRef(null);
  const audioCtxRef = useRef(null);
  const analyserRef = useRef(null);
  const durationTimerRef = useRef(null);
  const chunkCycleTimerRef = useRef(null);
  const seqRef = useRef(0);
  const reconnectAttemptsRef = useRef(0);
  const endingRef = useRef(false);
  const pausedRef = useRef(false);
  const forceSendRef = useRef(false);
  const activeSpeakerRef = useRef("A");
  const langARef = useRef("English");
  const langBRef = useRef("Hindi");
  const voiceARef = useRef("");
  const voiceBRef = useRef("");
  const autoPlayRef = useRef(true);
  const mutedRef = useRef(false);

  const audioQueueRef = useRef([]);
  const isAudioPlayingRef = useRef(false);
  const currentAudioRef = useRef(null);
  const createdUrlsRef = useRef([]);
  const playNextRef = useRef(null);
  const startLoopRef = useRef(null);
  const connectWsRef = useRef(null);

  const effectiveVoiceA =
    voices.some((v) => v.language === speakerALang && v.id === voiceA)
      ? voiceA
      : voices.find((v) => v.language === speakerALang)?.id || "";

  const effectiveVoiceB =
    voices.some((v) => v.language === speakerBLang && v.id === voiceB)
      ? voiceB
      : voices.find((v) => v.language === speakerBLang)?.id || "";

  useEffect(() => {
    activeSpeakerRef.current = activeSpeaker;
  }, [activeSpeaker]);

  useEffect(() => {
    langARef.current = speakerALang;
  }, [speakerALang]);

  useEffect(() => {
    langBRef.current = speakerBLang;
  }, [speakerBLang]);

  useEffect(() => {
    voiceARef.current = effectiveVoiceA;
  }, [effectiveVoiceA]);

  useEffect(() => {
    voiceBRef.current = effectiveVoiceB;
  }, [effectiveVoiceB]);

  useEffect(() => {
    autoPlayRef.current = autoPlay;
  }, [autoPlay]);

  useEffect(() => {
    mutedRef.current = muted;
    if (currentAudioRef.current) {
      currentAudioRef.current.muted = muted;
    }
  }, [muted]);

  const loadMetadata = useCallback(async (signal) => {
    const [voicesRes, sessRes] = await Promise.allSettled([
      voiceApi.listVoices(signal),
      voiceApi.listSessions({ limit: 20, offset: 0 }, signal),
    ]);
    if (signal?.aborted) return;
    if (voicesRes.status === "fulfilled") {
      setVoices(voicesRes.value.voices || []);
      setSttConfigured(Boolean(voicesRes.value.stt_configured));
    }
    if (sessRes.status === "fulfilled") {
      setSessions(sessRes.value.items || []);
    }
    setSessionsLoading(false);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        loadMetadata(controller.signal);
      }
    });
    return () => controller.abort();
  }, [loadMetadata]);

  const playNextInQueue = useCallback(() => {
    if (isAudioPlayingRef.current || mutedRef.current) return;
    const nextUrl = audioQueueRef.current.shift();
    if (!nextUrl) return;

    isAudioPlayingRef.current = true;
    const audio = new Audio(nextUrl);
    audio.muted = mutedRef.current;
    currentAudioRef.current = audio;

    const finish = () => {
      isAudioPlayingRef.current = false;
      currentAudioRef.current = null;
      playNextRef.current?.();
    };

    audio.onended = finish;
    audio.onerror = finish;
    audio.play().catch(finish);
  }, []);

  useEffect(() => {
    playNextRef.current = playNextInQueue;
  }, [playNextInQueue]);

  const enqueueAudioPlayback = useCallback(
    (url, forcePlay = false) => {
      if (!url) return;
      if (forcePlay) {
        if (currentAudioRef.current) {
          currentAudioRef.current.pause();
          currentAudioRef.current = null;
          isAudioPlayingRef.current = false;
        }
        audioQueueRef.current.unshift(url);
        playNextInQueue();
        return;
      }
      if (!autoPlayRef.current || mutedRef.current) return;
      audioQueueRef.current.push(url);
      playNextInQueue();
    },
    [playNextInQueue]
  );

  const stopRecorderOnly = useCallback(() => {
    if (chunkCycleTimerRef.current) {
      clearTimeout(chunkCycleTimerRef.current);
      chunkCycleTimerRef.current = null;
    }
    try {
      if (recorderRef.current?.state === "recording") {
        recorderRef.current.stop();
      }
    } catch {
      // Ignore stop errors
    }
    recorderRef.current = null;
  }, []);

  const cleanupAllResources = useCallback(() => {
    if (durationTimerRef.current) {
      clearInterval(durationTimerRef.current);
      durationTimerRef.current = null;
    }
    stopRecorderOnly();

    if (wsRef.current) {
      try {
        wsRef.current.close(1000);
      } catch {
        // Ignore close errors
      }
      wsRef.current = null;
    }

    stopMediaStream(streamRef.current);
    streamRef.current = null;

    if (audioCtxRef.current && audioCtxRef.current.state !== "closed") {
      audioCtxRef.current.close().catch(() => {});
    }
    audioCtxRef.current = null;
    analyserRef.current = null;

    if (currentAudioRef.current) {
      currentAudioRef.current.pause();
      currentAudioRef.current = null;
    }
    audioQueueRef.current = [];
    isAudioPlayingRef.current = false;
  }, [stopRecorderOnly]);

  useEffect(() => {
    return () => {
      endingRef.current = true;
      cleanupAllResources();
      createdUrlsRef.current.forEach((url) => URL.revokeObjectURL(url));
      createdUrlsRef.current = [];
    };
  }, [cleanupAllResources]);

  const measureChunkHasSpeech = useCallback((maxRmsObserved) => {
    // If analyser couldn't run, allow chunk; otherwise skip pure silence
    if (maxRmsObserved === null) return true;
    return maxRmsObserved >= SILENCE_RMS_THRESHOLD;
  }, []);

  const startChunkRecordingLoop = useCallback(() => {
    if (
      endingRef.current ||
      pausedRef.current ||
      !streamRef.current ||
      wsRef.current?.readyState !== WebSocket.OPEN
    ) {
      return;
    }

    const stream = streamRef.current;
    const mimeType = getBestAudioMimeType();
    const recorder = mimeType
      ? new MediaRecorder(stream, { mimeType })
      : new MediaRecorder(stream);

    recorderRef.current = recorder;
    const segmentChunks = [];
    const speakerSnapshot = activeSpeakerRef.current;
    const sourceSnapshot =
      speakerSnapshot === "A" ? langARef.current : langBRef.current;
    const targetSnapshot =
      speakerSnapshot === "A" ? langBRef.current : langARef.current;
    const voiceSnapshot =
      speakerSnapshot === "A" ? voiceBRef.current : voiceARef.current;

    let maxRms =
      analyserRef.current && audioCtxRef.current?.state === "running"
        ? 0
        : null;
    let rmsRaf = null;

    if (analyserRef.current) {
      const analyser = analyserRef.current;
      const samples = new Uint8Array(analyser.fftSize);
      const sampleRms = () => {
        if (recorder.state !== "recording") return;
        if (audioCtxRef.current?.state === "running") {
          analyser.getByteTimeDomainData(samples);
          let sumSq = 0;
          for (let i = 0; i < samples.length; i++) {
            const norm = (samples[i] - 128) / 128;
            sumSq += norm * norm;
          }
          const rms = Math.sqrt(sumSq / samples.length);
          if (maxRms === null || rms > maxRms) maxRms = rms;
        }
        rmsRaf = requestAnimationFrame(sampleRms);
      };
      rmsRaf = requestAnimationFrame(sampleRms);
    }

    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) {
        segmentChunks.push(event.data);
      }
    };

    recorder.onstop = async () => {
      if (rmsRaf) cancelAnimationFrame(rmsRaf);
      const forcedSend = forceSendRef.current;
      forceSendRef.current = false;

      const shouldContinue =
        !endingRef.current &&
        !pausedRef.current &&
        streamRef.current &&
        wsRef.current?.readyState === WebSocket.OPEN;

      if (shouldContinue) {
        startLoopRef.current?.();
      }

      if (endingRef.current || segmentChunks.length === 0) return;
      if (!forcedSend && !measureChunkHasSpeech(maxRms)) return;

      const finalMime = recorder.mimeType || mimeType || "audio/webm";
      const blob = new Blob(segmentChunks, { type: finalMime });
      if (!blob.size) return;

      try {
        const audioBase64 = await blobToBase64(blob);
        if (wsRef.current?.readyState === WebSocket.OPEN) {
          seqRef.current += 1;
          setPendingChunks((c) => c + 1);
          wsRef.current.send(
            JSON.stringify({
              type: "audio_chunk",
              seq: seqRef.current,
              speaker: `Speaker ${speakerSnapshot}`,
              source_language: sourceSnapshot,
              target_language: targetSnapshot,
              voice: voiceSnapshot || null,
              mime_type: finalMime,
              audio_base64: audioBase64,
              save_to_history: true,
            })
          );
        }
      } catch {
        // Ignore encoding error on teardown
      }
    };

    recorder.start();
    chunkCycleTimerRef.current = setTimeout(() => {
      if (recorder.state === "recording") {
        recorder.stop();
      }
    }, CHUNK_DURATION_MS);
  }, [measureChunkHasSpeech]);

  useEffect(() => {
    startLoopRef.current = startChunkRecordingLoop;
  }, [startChunkRecordingLoop]);

  const connectWebSocket = useCallback(
    (sessionId) => {
      if (endingRef.current) return;

      setWsStatus(reconnectAttemptsRef.current > 0 ? "reconnecting" : "connecting");
      const ws = new WebSocket(buildVoiceWebSocketUrl(sessionId));
      wsRef.current = ws;

      ws.onopen = () => {
        reconnectAttemptsRef.current = 0;
        setWsStatus("connected");
        setErrorMessage("");
        if (!pausedRef.current) {
          startChunkRecordingLoop();
        }
      };

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === "transcript_result") {
            setPendingChunks((c) => Math.max(0, c - 1));
            let audioUrl = "";
            if (msg.audio_base64) {
              const blob = base64ToBlob(
                msg.audio_base64,
                msg.audio_mime_type || "audio/mpeg"
              );
              audioUrl = URL.createObjectURL(blob);
              createdUrlsRef.current.push(audioUrl);
            }

            const entry = {
              id: `${msg.seq || Date.now()}-${Math.random()}`,
              ...msg,
              audioUrl,
            };

            setTranscripts((prev) => [...prev, entry]);
            if (msg.speaker === "Speaker A") {
              setLatestA(entry);
            } else {
              setLatestB(entry);
            }

            onSaveHistory?.({
              id: Date.now(),
              source_language: msg.source_language,
              target_language: msg.target_language,
              detected_language: msg.detected_language,
              source_text: msg.original_text,
              translated_text: msg.translated_text,
              provider: msg.translation_provider,
              source_type: "voice",
              created_at: new Date().toISOString(),
            });

            if (audioUrl) {
              enqueueAudioPlayback(audioUrl, false);
            }
          } else if (msg.type === "error") {
            setPendingChunks((c) => Math.max(0, c - 1));
            setErrorMessage(msg.detail || "Live voice processing error.");
          } else if (msg.type === "chunk_skipped") {
            setPendingChunks((c) => Math.max(0, c - 1));
          }
        } catch {
          setPendingChunks((c) => Math.max(0, c - 1));
        }
      };

      ws.onerror = () => {
        setPendingChunks(0);
      };

      ws.onclose = (event) => {
        if (endingRef.current) {
          setWsStatus("disconnected");
          return;
        }
        if (event.code === 4001 || event.code === 4004) {
          setWsStatus("disconnected");
          setErrorMessage(event.reason || "WebSocket session rejected.");
          cleanupAllResources();
          setSessionState("idle");
          return;
        }
        // Safe reconnect on temporary network drops
        if (reconnectAttemptsRef.current < 3 && sessionIdRef.current) {
          reconnectAttemptsRef.current += 1;
          setWsStatus("reconnecting");
          stopRecorderOnly();
          setTimeout(() => {
            if (!endingRef.current && sessionIdRef.current) {
              connectWsRef.current?.(sessionIdRef.current);
            }
          }, 1200 * reconnectAttemptsRef.current);
        } else {
          setWsStatus("disconnected");
          setErrorMessage("Live connection interrupted. Please restart the session.");
        }
      };
    },
    [cleanupAllResources, enqueueAudioPlayback, onSaveHistory, startChunkRecordingLoop, stopRecorderOnly]
  );

  useEffect(() => {
    connectWsRef.current = connectWebSocket;
  }, [connectWebSocket]);

  const startConversation = async () => {
    if (sessionState !== "idle") return;
    setErrorMessage("");

    if (!isSecureAudioContext()) {
      setErrorMessage(
        "Microphone access requires HTTPS (or localhost) for live conversations."
      );
      return;
    }

    if (!isMicrophoneSupported()) {
      setMicPermission("unsupported");
      setErrorMessage(
        "Microphone recording (MediaDevices / MediaRecorder) is unsupported in this browser."
      );
      return;
    }

    endingRef.current = false;
    pausedRef.current = false;
    seqRef.current = 0;
    reconnectAttemptsRef.current = 0;
    setSessionState("connecting");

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
      setMicPermission("granted");

      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        const ctx = new AudioCtx();
        if (ctx.state === "suspended") {
          ctx.resume().catch(() => {});
        }
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 512;
        const src = ctx.createMediaStreamSource(stream);
        src.connect(analyser);
        audioCtxRef.current = ctx;
        analyserRef.current = analyser;
      }

      const created = await voiceApi.createSession({
        mode: "live",
        title: `${speakerALang} ↔ ${speakerBLang}`,
        speaker_a_language: speakerALang,
        speaker_b_language: speakerBLang,
      });

      sessionIdRef.current = created.id;
      setElapsedSeconds(0);
      setSessionState("active");

      const startedAt = Date.now();
      durationTimerRef.current = setInterval(() => {
        if (!pausedRef.current) {
          setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
        }
      }, 500);

      connectWebSocket(created.id);
    } catch (err) {
      cleanupAllResources();
      setSessionState("idle");
      if (err?.name === "NotAllowedError" || err?.name === "PermissionDeniedError") {
        setMicPermission("denied");
      }
      setErrorMessage(
        err?.name
          ? getMicrophoneErrorMessage(err)
          : err?.message || "Could not start live conversation."
      );
    }
  };

  const togglePause = () => {
    if (sessionState !== "active" && sessionState !== "paused") return;
    const nextPaused = !pausedRef.current;
    pausedRef.current = nextPaused;
    setSessionState(nextPaused ? "paused" : "active");

    if (nextPaused) {
      stopRecorderOnly();
      wsRef.current?.send(
        JSON.stringify({ type: "pause", duration_seconds: elapsedSeconds })
      );
    } else {
      wsRef.current?.send(JSON.stringify({ type: "resume" }));
      startChunkRecordingLoop();
    }
  };

  const endConversation = async () => {
    endingRef.current = true;
    const sid = sessionIdRef.current;
    const duration = elapsedSeconds;

    if (wsRef.current?.readyState === WebSocket.OPEN) {
      try {
        wsRef.current.send(
          JSON.stringify({ type: "end", duration_seconds: duration })
        );
      } catch {
        // Ignore send errors on close
      }
    }

    cleanupAllResources();
    sessionIdRef.current = null;
    setSessionState("idle");
    setWsStatus("disconnected");
    setPendingChunks(0);

    if (sid) {
      try {
        await voiceApi.updateSession(sid, {
          status: "ended",
          duration_seconds: duration,
        });
      } catch {
        // Ignore status update errors
      }
      loadMetadata();
    }
  };

  const flushCurrentTurn = (forceSend = false) => {
    if (recorderRef.current?.state === "recording") {
      if (forceSend) {
        forceSendRef.current = true;
      }
      if (chunkCycleTimerRef.current) {
        clearTimeout(chunkCycleTimerRef.current);
        chunkCycleTimerRef.current = null;
      }
      recorderRef.current.stop();
    }
  };

  const switchActiveSpeaker = (nextSpeaker) => {
    if (activeSpeaker === nextSpeaker) return;
    setActiveSpeaker(nextSpeaker);
    activeSpeakerRef.current = nextSpeaker;
    flushCurrentTurn(false);
  };

  const clearTranscripts = () => {
    setTranscripts([]);
    setLatestA(null);
    setLatestB(null);
    setErrorMessage("");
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

  const isRunning = sessionState === "active" || sessionState === "paused";

  return (
    <div className="workspace-page live-conversation-page">
      <div className="voice-page-header">
        <div className="page-title-block">
          <div className="page-title-icon">
            <MessagesSquare />
          </div>

          <div>
            <span className="page-eyebrow">TWO-WAY LIVE INTERPRETER</span>
            <h1>Live conversation mode</h1>
            <p>
              Two-way near-real-time speech translation between Speaker A and
              Speaker B over authenticated WebSocket chunks.
            </p>
          </div>
        </div>

        <span className="preview-chip">
          <Radio size={13} />
          NEAR REAL-TIME (CHUNKED)
        </span>
      </div>

      {!sttConfigured && (
        <div className="camera-alert info" role="status">
          <span>
            Configure <code>STT_API_KEY</code> (or <code>OPENAI_API_KEY</code> /
            local <code>STT_BASE_URL</code>) in <code>backend/.env</code> to
            enable live Whisper speech recognition on audio chunks.
          </span>
        </div>
      )}

      {/* SESSION BAR */}
      <div className="live-session-bar">
        <div className="live-session-controls">
          {!isRunning ? (
            <button
              type="button"
              className="camera-btn camera-btn-primary"
              onClick={startConversation}
              disabled={sessionState === "connecting"}
            >
              <Play size={16} />
              {sessionState === "connecting"
                ? "Starting session..."
                : "Start Conversation"}
            </button>
          ) : (
            <>
              <button
                type="button"
                className="camera-btn camera-btn-accent"
                onClick={() => flushCurrentTurn(true)}
                disabled={sessionState === "paused"}
              >
                <Radio size={15} />
                Send Turn Now
              </button>

              <button
                type="button"
                className="camera-btn camera-btn-secondary"
                onClick={togglePause}
              >
                {sessionState === "paused" ? (
                  <Play size={16} />
                ) : (
                  <Pause size={16} />
                )}
                {sessionState === "paused" ? "Resume" : "Pause"}
              </button>

              <button
                type="button"
                className="camera-btn camera-btn-danger"
                onClick={endConversation}
              >
                <Square size={15} />
                End Conversation
              </button>
            </>
          )}

          <button
            type="button"
            className="camera-btn camera-btn-ghost"
            onClick={clearTranscripts}
            disabled={transcripts.length === 0}
          >
            <Trash2 size={15} />
            Clear History
          </button>
        </div>

        <div className="live-session-telemetry">
          <span className={`live-ws-badge ws-${wsStatus}`}>
            {wsStatus === "connected" ? <Wifi size={13} /> : <WifiOff size={13} />}
            {wsStatus.toUpperCase()}
          </span>

          <span className="live-mic-badge">
            MIC: {micPermission.toUpperCase()}
          </span>

          <span className="voice-timer">{formatDuration(elapsedSeconds)}</span>

          <label className="live-toggle-pill">
            <input
              type="checkbox"
              checked={autoPlay}
              onChange={(e) => setAutoPlay(e.target.checked)}
            />
            <span>Auto-play</span>
          </label>

          <button
            type="button"
            className="camera-btn camera-btn-secondary live-mute-btn"
            onClick={() => setMuted((m) => !m)}
            aria-label={muted ? "Unmute output" : "Mute output"}
          >
            {muted ? <VolumeX size={15} /> : <Volume2 size={15} />}
            {muted ? "Muted" : "Sound On"}
          </button>
        </div>
      </div>

      {errorMessage && (
        <div className="camera-alert error" role="alert">
          <AlertCircle size={16} />
          <span>{errorMessage}</span>
        </div>
      )}

      {/* TWO-WAY SPEAKER PANELS */}
      <div className="live-speakers-grid">
        <SpeakerCard
          speakerName="Speaker A"
          side="a"
          languages={languages}
          language={speakerALang}
          setLanguage={setSpeakerALang}
          voices={voices}
          selectedVoice={effectiveVoiceA}
          setSelectedVoice={setVoiceA}
          isActiveSpeaker={activeSpeaker === "A"}
          isSessionActive={isRunning}
          isPaused={sessionState === "paused"}
          isProcessing={isProcessingChunk}
          latestMessage={latestA}
          onSelectSpeaker={() => switchActiveSpeaker("A")}
          onPlayAudio={(url) => enqueueAudioPlayback(url, true)}
        />

        <SpeakerCard
          speakerName="Speaker B"
          side="b"
          languages={languages}
          language={speakerBLang}
          setLanguage={setSpeakerBLang}
          voices={voices}
          selectedVoice={effectiveVoiceB}
          setSelectedVoice={setVoiceB}
          isActiveSpeaker={activeSpeaker === "B"}
          isSessionActive={isRunning}
          isPaused={sessionState === "paused"}
          isProcessing={isProcessingChunk}
          latestMessage={latestB}
          onSelectSpeaker={() => switchActiveSpeaker("B")}
          onPlayAudio={(url) => enqueueAudioPlayback(url, true)}
        />
      </div>

      {/* LIVE TRANSCRIPT HISTORY */}
      <section className="recent-panel live-transcript-feed">
        <div className="panel-heading">
          <div>
            <span className="page-eyebrow">CONVERSATION STREAM</span>
            <h2>Live transcript history</h2>
          </div>
          <small>{transcripts.length} turns</small>
        </div>

        <div className="live-transcript-list">
          {transcripts.map((item) => (
            <div className="voice-detail-msg" key={item.id}>
              <div className="voice-detail-msg-meta">
                <strong>{item.speaker}</strong>
                <span>
                  {item.source_language} <ArrowRight size={12} />{" "}
                  {item.target_language}
                </span>
              </div>
              <p className="voice-detail-orig">{item.original_text}</p>
              <p className="voice-detail-trans">{item.translated_text}</p>
            </div>
          ))}

          {transcripts.length === 0 && (
            <p className="empty-state">
              Start a conversation session and speak to see live two-way
              translations here.
            </p>
          )}
        </div>
      </section>

      <VoiceSessionHistory
        sessions={sessions}
        loading={sessionsLoading}
        onDeleteSession={handleDeleteSession}
        onClearSessions={handleClearSessions}
      />
    </div>
  );
}
