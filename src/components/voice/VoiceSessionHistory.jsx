import { useState } from "react";
import {
  ArrowRight,
  Clock3,
  Eye,
  History,
  Loader2,
  Trash2,
  X,
} from "lucide-react";

import { voiceApi } from "../../services/api";
import { formatDuration } from "../../utils/audio";

function formatSessionDate(isoString) {
  if (!isoString) return "";
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return isoString;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function VoiceSessionHistory({
  sessions = [],
  loading = false,
  onDeleteSession,
  onClearSessions,
}) {
  const [selectedSession, setSelectedSession] = useState(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState("");

  const openSession = async (sessionId) => {
    setLoadingDetail(true);
    setDetailError("");
    try {
      const detail = await voiceApi.getSession(sessionId);
      setSelectedSession(detail);
    } catch (err) {
      setDetailError(err?.message || "Failed to load session transcript.");
    } finally {
      setLoadingDetail(false);
    }
  };

  return (
    <section className="voice-history-panel">
      <div className="panel-heading">
        <div>
          <span className="page-eyebrow">VOICE ARCHIVE</span>
          <h2>Past voice sessions</h2>
        </div>

        <button
          type="button"
          className="secondary-action"
          onClick={onClearSessions}
          disabled={sessions.length === 0 || loading}
        >
          <Trash2 size={14} />
          Clear voice history
        </button>
      </div>

      {detailError && (
        <div className="camera-alert error" role="alert">
          <span>{detailError}</span>
        </div>
      )}

      {selectedSession && (
        <div className="voice-session-detail">
          <div className="voice-session-detail-head">
            <div>
              <strong>{selectedSession.title}</strong>
              <small>
                {selectedSession.mode.toUpperCase()} ·{" "}
                {formatDuration(selectedSession.duration_seconds)} ·{" "}
                {selectedSession.message_count} messages
              </small>
            </div>

            <button
              type="button"
              className="icon-delete-btn"
              onClick={() => setSelectedSession(null)}
              aria-label="Close transcript"
            >
              <X size={15} />
            </button>
          </div>

          <div className="voice-detail-messages">
            {selectedSession.messages?.map((msg) => (
              <div className="voice-detail-msg" key={msg.id}>
                <div className="voice-detail-msg-meta">
                  <strong>{msg.speaker}</strong>
                  <span>
                    {msg.source_language} <ArrowRight size={12} />{" "}
                    {msg.target_language}
                  </span>
                </div>
                <p className="voice-detail-orig">{msg.original_text}</p>
                <p className="voice-detail-trans">{msg.translated_text}</p>
              </div>
            ))}

            {(!selectedSession.messages ||
              selectedSession.messages.length === 0) && (
              <p className="empty-state">No transcript entries in this session.</p>
            )}
          </div>
        </div>
      )}

      <div className="voice-sessions-list">
        {sessions.map((session) => (
          <div className="voice-session-row" key={session.id}>
            <div className="voice-session-info">
              <strong>
                {session.title}
                <span className="voice-mode-tag">{session.mode}</span>
              </strong>
              <small>
                <Clock3 size={12} />
                {formatSessionDate(session.created_at)} ·{" "}
                {session.message_count} entries
                {session.duration_seconds > 0
                  ? ` · ${formatDuration(session.duration_seconds)}`
                  : ""}
              </small>
            </div>

            <div className="history-card-actions">
              <button
                type="button"
                className="secondary-action voice-reopen-btn"
                onClick={() => openSession(session.id)}
                disabled={loadingDetail}
              >
                {loadingDetail ? (
                  <Loader2 size={14} className="camera-spin" />
                ) : (
                  <Eye size={14} />
                )}
                Transcript
              </button>

              <button
                type="button"
                className="icon-delete-btn"
                onClick={() => {
                  if (selectedSession?.id === session.id) {
                    setSelectedSession(null);
                  }
                  onDeleteSession?.(session.id);
                }}
                aria-label="Delete voice session"
              >
                <Trash2 size={14} />
              </button>
            </div>
          </div>
        ))}

        {loading && sessions.length === 0 && (
          <div className="empty-state">
            <Loader2 size={22} className="camera-spin" />
            <p>Loading voice sessions...</p>
          </div>
        )}

        {!loading && sessions.length === 0 && (
          <div className="empty-state">
            <History size={26} />
            <p>No voice sessions recorded yet.</p>
          </div>
        )}
      </div>
    </section>
  );
}
