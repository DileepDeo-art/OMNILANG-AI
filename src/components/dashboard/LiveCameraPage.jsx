import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Camera,
  CameraOff,
  Check,
  Copy,
  Globe2,
  Loader2,
  RefreshCw,
  ScanText,
  Sparkles,
  Trash2,
  Video,
  Zap,
} from "lucide-react";

import { ocrApi, translationApi } from "../../services/api";
import { CameraOcrEngine } from "../../utils/ocr";
import { languageOptions } from "../../utils/translation";

function isLikelyMobile() {
  if (typeof window === "undefined") return false;
  return (
    window.matchMedia?.("(pointer: coarse)")?.matches ||
    /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "")
  );
}

function getCameraErrorMessage(error) {
  if (!error) return "Unable to access camera.";

  switch (error.name) {
    case "NotAllowedError":
    case "PermissionDeniedError":
      return "Camera permission was denied. Allow camera access in your browser site settings and try again.";
    case "NotFoundError":
    case "DevicesNotFoundError":
      return "No camera was found on this device. Connect a webcam or switch to a device with a camera.";
    case "NotReadableError":
    case "TrackStartError":
      return "Camera is currently in use by another app or browser tab. Close the other app and retry.";
    case "OverconstrainedError":
    case "ConstraintNotSatisfiedError":
      return "The requested camera is unavailable on this device. Try switching cameras.";
    case "SecurityError":
      return "Camera access requires a secure HTTPS connection or localhost.";
    default:
      return error.message || "Could not start the camera stream.";
  }
}

export default function LiveCameraPage({
  languages = languageOptions,
  sourceLanguage,
  setSourceLanguage,
  targetLanguage,
  setTargetLanguage,
  onSaveHistory,
  onOpenInWorkspace,
}) {
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const ocrEngineRef = useRef(null);
  const translateAbortRef = useRef(null);
  const debounceTimerRef = useRef(null);
  const inFlightSaveRef = useRef(false);
  const lastTranslatedKeyRef = useRef("");

  const [cameraState, setCameraState] = useState("idle"); // idle | starting | active | error
  const [errorMessage, setErrorMessage] = useState("");
  const [infoMessage, setInfoMessage] = useState("");
  const [cameras, setCameras] = useState([]);
  const [activeDeviceId, setActiveDeviceId] = useState("");
  const [facingMode, setFacingMode] = useState(() =>
    isLikelyMobile() ? "environment" : "user"
  );

  const [snapshotUrl, setSnapshotUrl] = useState("");
  const [showSnapshot, setShowSnapshot] = useState(false);

  const [isProcessingOcr, setIsProcessingOcr] = useState(false);
  const [isTranslating, setIsTranslating] = useState(false);
  const [ocrProgress, setOcrProgress] = useState({
    status: "",
    progress: 0,
  });

  const [detectedText, setDetectedText] = useState("");
  const [ocrMeta, setOcrMeta] = useState({
    confidence: null,
    provider: "",
  });
  const [translationState, setTranslationState] = useState({
    translatedText: "",
    detectedLanguage: null,
    provider: "",
    cacheHit: false,
    latencyMs: null,
    error: "",
  });
  const [copied, setCopied] = useState(false);

  const sourceOptions = useMemo(() => {
    const names = languages.filter((item) => item !== "Auto Detect");
    return ["Auto Detect", ...names];
  }, [languages]);

  const targetOptions = useMemo(
    () => languages.filter((item) => item !== "Auto Detect"),
    [languages]
  );

  const stopStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => {
        try {
          track.stop();
        } catch {
          // Ignore track stop errors
        }
      });
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
  }, []);

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return [];
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      const videoInputs = devices.filter(
        (device) => device.kind === "videoinput"
      );
      setCameras(videoInputs);
      return videoInputs;
    } catch {
      return [];
    }
  }, []);

  const attachStreamToVideo = useCallback(async (stream) => {
    const video = videoRef.current;
    if (!video) return;
    video.srcObject = stream;
    try {
      await video.play();
    } catch {
      // Autoplay with muted playsInline usually resolves immediately
    }
  }, []);

  const startCamera = useCallback(
    async ({ deviceId = "", nextFacingMode = facingMode } = {}) => {
      setErrorMessage("");
      setInfoMessage("");

      const isLocalhost =
        typeof window !== "undefined" &&
        (window.location.hostname === "localhost" ||
          window.location.hostname === "127.0.0.1" ||
          window.location.hostname === "::1");

      if (
        typeof window !== "undefined" &&
        !window.isSecureContext &&
        !isLocalhost
      ) {
        setCameraState("error");
        setErrorMessage(
          "Camera access requires HTTPS (or localhost). Open OMNILANG over HTTPS to enable live camera."
        );
        return;
      }

      if (
        typeof navigator === "undefined" ||
        !navigator.mediaDevices ||
        typeof navigator.mediaDevices.getUserMedia !== "function"
      ) {
        setCameraState("error");
        setErrorMessage(
          "Camera API (navigator.mediaDevices.getUserMedia) is not supported in this browser."
        );
        return;
      }

      stopStream();
      setCameraState("starting");

      const videoConstraints = deviceId
        ? {
            deviceId: { exact: deviceId },
            width: { ideal: 1280 },
            height: { ideal: 720 },
          }
        : {
            facingMode: { ideal: nextFacingMode },
            width: { ideal: 1280 },
            height: { ideal: 720 },
          };

      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: videoConstraints,
          audio: false,
        });

        streamRef.current = stream;
        await attachStreamToVideo(stream);

        const activeTrack = stream.getVideoTracks()[0];
        const settings = activeTrack?.getSettings?.() || {};
        if (settings.deviceId) {
          setActiveDeviceId(settings.deviceId);
        }
        if (settings.facingMode) {
          setFacingMode(settings.facingMode);
        }

        await refreshDevices();
        setShowSnapshot(false);
        setCameraState("active");
      } catch (error) {
        if (deviceId && error?.name === "OverconstrainedError") {
          try {
            const fallbackStream = await navigator.mediaDevices.getUserMedia({
              video: { facingMode: { ideal: nextFacingMode } },
              audio: false,
            });
            streamRef.current = fallbackStream;
            await attachStreamToVideo(fallbackStream);
            await refreshDevices();
            setShowSnapshot(false);
            setCameraState("active");
            return;
          } catch (fallbackError) {
            stopStream();
            setCameraState("error");
            setErrorMessage(getCameraErrorMessage(fallbackError));
            return;
          }
        }

        stopStream();
        setCameraState("error");
        setErrorMessage(getCameraErrorMessage(error));
      }
    },
    [attachStreamToVideo, facingMode, refreshDevices, stopStream]
  );

  const stopCamera = useCallback(() => {
    stopStream();
    setCameraState("idle");
    setInfoMessage("");
  }, [stopStream]);

  const switchCamera = useCallback(async () => {
    if (cameraState !== "active") return;
    setErrorMessage("");
    setInfoMessage("");

    const available = await refreshDevices();
    if (available.length > 1) {
      const currentIndex = available.findIndex(
        (cam) => cam.deviceId === activeDeviceId
      );
      const nextCamera = available[(currentIndex + 1) % available.length];
      await startCamera({ deviceId: nextCamera.deviceId });
      return;
    }

    const nextFacing = facingMode === "environment" ? "user" : "environment";
    setFacingMode(nextFacing);
    await startCamera({ nextFacingMode: nextFacing });

    if (available.length <= 1) {
      setInfoMessage("Only one camera was reported by this browser.");
    }
  }, [activeDeviceId, cameraState, facingMode, refreshDevices, startCamera]);

  const executeBackendTranslation = useCallback(
    async (textToTranslate, { saveToHistory = false, force = false } = {}) => {
      const clean = textToTranslate.trim();
      if (!clean) return;

      const normalizedSource =
        sourceLanguage === "Auto Detect" ? "auto" : sourceLanguage;
      const requestKey = `${normalizedSource}|${targetLanguage}|${clean}`;

      if (
        !force &&
        !saveToHistory &&
        (requestKey === lastTranslatedKeyRef.current || inFlightSaveRef.current)
      ) {
        return;
      }

      if (saveToHistory && debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = null;
      }

      translateAbortRef.current?.abort();
      const controller = new AbortController();
      translateAbortRef.current = controller;
      if (saveToHistory) {
        inFlightSaveRef.current = true;
      }

      setIsTranslating(true);
      setTranslationState((prev) => ({ ...prev, error: "" }));

      try {
        const res = await translationApi.translate(
          {
            text: clean,
            source_language: normalizedSource,
            target_language: targetLanguage,
            source_type: "camera",
            save_to_history: saveToHistory,
          },
          controller.signal
        );

        lastTranslatedKeyRef.current = requestKey;
        setTranslationState({
          translatedText: res.translated_text,
          detectedLanguage: res.detected_language,
          provider: res.provider,
          cacheHit: Boolean(res.cache_hit),
          latencyMs: res.latency_ms ?? null,
          error: "",
        });

        if (saveToHistory && res.history_id) {
          onSaveHistory?.({
            id: res.history_id,
            source_language: res.source_language,
            target_language: res.target_language,
            detected_language: res.detected_language,
            source_text: res.source_text,
            translated_text: res.translated_text,
            provider: res.provider,
            source_type: "camera",
            created_at: new Date().toISOString(),
          });
        }
      } catch (error) {
        if (error?.name === "AbortError") return;
        setTranslationState((prev) => ({
          ...prev,
          translatedText: "",
          error:
            error?.message ||
            "Translation failed. Ensure the backend translation provider is configured.",
        }));
      } finally {
        if (saveToHistory) {
          inFlightSaveRef.current = false;
        }
        if (!controller.signal.aborted) {
          setIsTranslating(false);
        }
      }
    },
    [onSaveHistory, sourceLanguage, targetLanguage]
  );

  // Debounced translation when the user edits detected text or switches target language
  useEffect(() => {
    const clean = detectedText.trim();
    if (!clean) {
      lastTranslatedKeyRef.current = "";
      return;
    }

    debounceTimerRef.current = setTimeout(() => {
      executeBackendTranslation(clean, { saveToHistory: false });
    }, 550);

    return () => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = null;
      }
    };
  }, [detectedText, executeBackendTranslation]);

  useEffect(() => {
    const mediaDevices = navigator.mediaDevices;
    const handleDeviceChange = () => {
      refreshDevices();
    };
    mediaDevices?.addEventListener?.("devicechange", handleDeviceChange);

    return () => {
      mediaDevices?.removeEventListener?.("devicechange", handleDeviceChange);
      translateAbortRef.current?.abort();
      stopStream();
      ocrEngineRef.current?.terminate();
    };
  }, [refreshDevices, stopStream]);

  const captureAndRecognize = async () => {
    const video = videoRef.current;
    const canvas = canvasRef.current;

    if (!video || !canvas || cameraState !== "active") {
      setErrorMessage("Start the camera before capturing a snapshot.");
      return;
    }

    if (video.readyState < 2 || !video.videoWidth || !video.videoHeight) {
      setErrorMessage("Camera feed is still warming up. Try again in a moment.");
      return;
    }

    setErrorMessage("");
    setInfoMessage("");
    setIsProcessingOcr(true);
    setOcrProgress({ status: "Capturing frame...", progress: 0.08 });

    const maxSide = 1600;
    const scale = Math.min(
      1,
      maxSide / Math.max(video.videoWidth, video.videoHeight)
    );
    const targetWidth = Math.max(1, Math.round(video.videoWidth * scale));
    const targetHeight = Math.max(1, Math.round(video.videoHeight * scale));

    canvas.width = targetWidth;
    canvas.height = targetHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      setIsProcessingOcr(false);
      setErrorMessage("Unable to initialize snapshot canvas.");
      return;
    }

    ctx.drawImage(video, 0, 0, targetWidth, targetHeight);
    const frameDataUrl = canvas.toDataURL("image/jpeg", 0.92);
    setSnapshotUrl(frameDataUrl);
    setShowSnapshot(true);

    try {
      let extractedText = "";
      let confidence = null;
      let ocrProvider = "backend";

      const blob = await new Promise((resolve) =>
        canvas.toBlob(resolve, "image/jpeg", 0.92)
      );

      if (blob) {
        const snapshotFile = new File([blob], "camera-snapshot.jpg", {
          type: "image/jpeg",
        });
        setOcrProgress({ status: "Sending snapshot to OCR API...", progress: 0.25 });

        try {
          const backendOcr = await ocrApi.extract(
            snapshotFile,
            sourceLanguage === "Auto Detect" ? "English" : sourceLanguage
          );
          extractedText = (backendOcr.extracted_text || "").trim();
          confidence = backendOcr.confidence ?? null;
          ocrProvider = backendOcr.ocr_provider || "backend";
        } catch (backendErr) {
          // If backend has no server-side Tesseract/OCR key configured (503) or is offline,
          // seamlessly use real client-side Tesseract.js OCR so browser camera still works.
          if (backendErr?.status !== 503 && backendErr?.status !== 0) {
            throw backendErr;
          }
          if (!ocrEngineRef.current) {
            ocrEngineRef.current = new CameraOcrEngine();
          }
          const ocrLang =
            sourceLanguage === "Auto Detect" ? "English" : sourceLanguage;
          const clientOcr = await ocrEngineRef.current.recognize(
            canvas,
            ocrLang,
            (progressUpdate) => setOcrProgress(progressUpdate)
          );
          extractedText = clientOcr.text;
          confidence = clientOcr.confidence;
          ocrProvider = "tesseract.js";
        }
      }

      setOcrMeta({ confidence, provider: ocrProvider });

      if (!extractedText) {
        setDetectedText("");
        setInfoMessage(
          "No readable text was detected in this snapshot. Move closer, improve lighting, or steady the camera."
        );
        return;
      }

      setDetectedText(extractedText);
      await executeBackendTranslation(extractedText, {
        saveToHistory: true,
        force: true,
      });
    } catch (error) {
      setErrorMessage(
        error?.message ||
          "OCR recognition failed. Check your network connection or backend OCR configuration."
      );
    } finally {
      setIsProcessingOcr(false);
      setOcrProgress({ status: "", progress: 0 });
    }
  };

  const swapLanguages = () => {
    if (sourceLanguage === "Auto Detect") return;
    setSourceLanguage(targetLanguage);
    setTargetLanguage(sourceLanguage);
  };

  const activeTranslation = detectedText.trim()
    ? translationState
    : {
        translatedText: "",
        detectedLanguage: null,
        provider: "",
        cacheHit: false,
        latencyMs: null,
        error: "",
      };

  const copyTranslation = async () => {
    if (!activeTranslation.translatedText) return;
    try {
      await navigator.clipboard.writeText(activeTranslation.translatedText);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  const activeCameraLabel =
    cameras.find((cam) => cam.deviceId === activeDeviceId)?.label ||
    (cameraState === "active"
      ? facingMode === "environment"
        ? "Rear Camera"
        : "Front Camera"
      : "No active feed");

  const isBusy = isProcessingOcr || isTranslating;

  return (
    <div className="workspace-page live-camera-page">
      <div className="page-title-block">
        <div className="page-title-icon">
          <Camera />
        </div>

        <div>
          <span className="page-eyebrow">MULTIMODAL VISION</span>
          <h1>Live camera translation</h1>
          <p>
            Capture visible text from your webcam or mobile camera, extract it
            via OCR, and translate through the OMNILANG backend API.
          </p>
        </div>
      </div>

      {/* LANGUAGE TOOLBAR */}
      <div className="translation-toolbar camera-language-toolbar">
        <div className="language-select">
          <label htmlFor="camera-source-lang">FROM</label>
          <select
            id="camera-source-lang"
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
          <label htmlFor="camera-target-lang">TO</label>
          <select
            id="camera-target-lang"
            value={targetLanguage}
            onChange={(e) => setTargetLanguage(e.target.value)}
          >
            {targetOptions.map((language) => (
              <option key={language}>{language}</option>
            ))}
          </select>
        </div>
      </div>

      {/* CAMERA + RESULTS WORKSPACE */}
      <div className="camera-workspace-grid">
        {/* LIVE FEED PANEL */}
        <section className="camera-feed-panel">
          <div className="camera-panel-header">
            <span className="camera-status-pill">
              <span
                className={`camera-status-dot ${
                  cameraState === "active" ? "live" : ""
                }`}
              />
              {isProcessingOcr
                ? "OCR PROCESSING"
                : cameraState === "active"
                  ? showSnapshot
                    ? "SNAPSHOT FROZEN"
                    : "CAMERA LIVE"
                  : cameraState === "starting"
                    ? "INITIALIZING..."
                    : "CAMERA STANDBY"}
            </span>

            <span className="camera-device-name" title={activeCameraLabel}>
              <Video size={13} />
              {activeCameraLabel}
            </span>
          </div>

          <div className="camera-viewport">
            <video
              ref={videoRef}
              autoPlay
              playsInline
              muted
              className={`camera-video ${
                cameraState === "active" && !showSnapshot ? "visible" : "hidden"
              }`}
            />

            {showSnapshot && snapshotUrl && (
              <img
                src={snapshotUrl}
                alt="Captured camera snapshot"
                className="camera-snapshot-preview"
              />
            )}

            {cameraState === "active" && !showSnapshot && (
              <div className="camera-reticle" aria-hidden="true">
                <span className="reticle-corner tl" />
                <span className="reticle-corner tr" />
                <span className="reticle-corner bl" />
                <span className="reticle-corner br" />
              </div>
            )}

            {cameraState !== "active" && !showSnapshot && (
              <div className="camera-placeholder">
                <div className="camera-placeholder-icon">
                  {cameraState === "starting" ? (
                    <Loader2 size={28} className="camera-spin" />
                  ) : cameraState === "error" ? (
                    <CameraOff size={28} />
                  ) : (
                    <Camera size={28} />
                  )}
                </div>

                <strong>
                  {cameraState === "starting"
                    ? "Requesting camera access..."
                    : cameraState === "error"
                      ? "Camera unavailable"
                      : "Camera preview is paused"}
                </strong>

                <p>
                  {cameraState === "error"
                    ? errorMessage
                    : "Press Start Camera to preview your webcam or rear mobile camera."}
                </p>
              </div>
            )}

            {isProcessingOcr && (
              <div className="camera-processing-overlay">
                <Loader2 size={26} className="camera-spin" />
                <strong>{ocrProgress.status || "Recognizing text..."}</strong>
                <span>
                  {Math.round((ocrProgress.progress || 0) * 100)}%
                </span>
              </div>
            )}

            <canvas ref={canvasRef} className="camera-hidden-canvas" />
          </div>

          {isProcessingOcr && (
            <div className="camera-progress-track" aria-label="OCR progress">
              <div
                className="camera-progress-fill"
                style={{
                  width: `${Math.max(8, Math.round((ocrProgress.progress || 0) * 100))}%`,
                }}
              />
            </div>
          )}

          {/* CONTROLS */}
          <div className="camera-controls">
            {cameraState !== "active" ? (
              <button
                type="button"
                className="camera-btn camera-btn-primary"
                onClick={() => startCamera()}
                disabled={cameraState === "starting"}
              >
                {cameraState === "starting" ? (
                  <Loader2 size={16} className="camera-spin" />
                ) : (
                  <Camera size={16} />
                )}
                Start Camera
              </button>
            ) : (
              <button
                type="button"
                className="camera-btn camera-btn-danger"
                onClick={stopCamera}
                disabled={isBusy}
              >
                <CameraOff size={16} />
                Stop Camera
              </button>
            )}

            <button
              type="button"
              className="camera-btn camera-btn-secondary"
              onClick={switchCamera}
              disabled={cameraState !== "active" || isBusy}
            >
              <RefreshCw size={16} />
              Switch Camera
            </button>

            <button
              type="button"
              className="camera-btn camera-btn-accent"
              onClick={captureAndRecognize}
              disabled={cameraState !== "active" || isBusy}
            >
              {isProcessingOcr ? (
                <Loader2 size={16} className="camera-spin" />
              ) : (
                <ScanText size={16} />
              )}
              {isProcessingOcr ? "Recognizing..." : "Capture Snapshot"}
            </button>

            {showSnapshot && cameraState === "active" && (
              <button
                type="button"
                className="camera-btn camera-btn-ghost"
                onClick={() => setShowSnapshot(false)}
                disabled={isBusy}
              >
                <Video size={15} />
                Resume Live Feed
              </button>
            )}
          </div>

          {errorMessage && cameraState !== "error" && (
            <div className="camera-alert error" role="alert">
              <AlertTriangle size={16} />
              <span>{errorMessage}</span>
            </div>
          )}

          {infoMessage && (
            <div className="camera-alert info" role="status">
              <Sparkles size={16} />
              <span>{infoMessage}</span>
            </div>
          )}
        </section>

        {/* OCR + TRANSLATION PANELS */}
        <section className="camera-results-column">
          <div className="translation-panel">
            <div className="editor-heading">
              <span>Detected original text</span>
              <span>
                {ocrMeta.confidence !== null
                  ? `OCR ${ocrMeta.confidence}% (${ocrMeta.provider})`
                  : ocrMeta.provider
                    ? `OCR: ${ocrMeta.provider}`
                    : `${detectedText.length} characters`}
              </span>
            </div>

            <textarea
              value={detectedText}
              onChange={(e) => setDetectedText(e.target.value)}
              placeholder="Capture a snapshot to extract visible text via OCR (or type/edit detected text here)..."
              rows={5}
            />

            <div className="editor-footer">
              <span>
                <Globe2 size={14} />
                {activeTranslation.detectedLanguage
                  ? `Detected: ${activeTranslation.detectedLanguage}`
                  : sourceLanguage}
              </span>

              <div className="camera-panel-footer-actions">
                {detectedText.trim() && (
                  <button
                    type="button"
                    onClick={() => onOpenInWorkspace?.(detectedText)}
                  >
                    <ArrowRight size={14} />
                    Open in Text Translation
                  </button>
                )}

                <button
                  type="button"
                  onClick={() => {
                    setDetectedText("");
                    setOcrMeta({ confidence: null, provider: "" });
                    setShowSnapshot(false);
                    setSnapshotUrl("");
                  }}
                >
                  <Trash2 size={15} />
                  Clear
                </button>
              </div>
            </div>
          </div>

          <div className="translation-panel result-panel">
            <div className="editor-heading">
              <span>Translated text</span>

              <span className="ai-label">
                <Sparkles size={13} />
                {activeTranslation.provider
                  ? `${activeTranslation.provider.toUpperCase()}${
                      activeTranslation.cacheHit ? " · CACHE HIT" : ""
                    }`
                  : "OMNILANG AI"}
              </span>
            </div>

            <div className="translation-result">
              {isBusy ? (
                <span className="camera-translating-state">
                  <Loader2 size={16} className="camera-spin" />
                  {isProcessingOcr
                    ? "Extracting text from snapshot..."
                    : "Translating detected text..."}
                </span>
              ) : activeTranslation.error ? (
                <div className="camera-demo-notice">
                  <strong>Translation Error</strong>
                  <p>{activeTranslation.error}</p>
                </div>
              ) : activeTranslation.translatedText ? (
                activeTranslation.translatedText
              ) : (
                "Translated output from captured camera text will appear here..."
              )}
            </div>

            {activeTranslation.latencyMs !== null && !activeTranslation.error && (
              <div className="camera-engine-footnote">
                <Zap size={12} />
                <span>
                  {activeTranslation.cacheHit ? "Redis cache hit" : "Live translation"} ·{" "}
                  {activeTranslation.latencyMs} ms
                </span>
              </div>
            )}

            <div className="editor-footer">
              <span>
                <Globe2 size={14} />
                {targetLanguage}
              </span>

              <button
                type="button"
                onClick={copyTranslation}
                disabled={!activeTranslation.translatedText}
              >
                {copied ? <Check size={15} /> : <Copy size={15} />}
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
