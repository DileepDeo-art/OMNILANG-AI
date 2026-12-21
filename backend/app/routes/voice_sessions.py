from datetime import datetime, timezone
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
import jwt
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.revoked_token import RevokedToken
from app.models.user import User
from app.models.voice_session import VoiceMessage, VoiceSession
from app.schemas.history import MessageResponse
from app.schemas.voice import (
    VoiceMessageResponse,
    VoiceSessionCreate,
    VoiceSessionDetailResponse,
    VoiceSessionListResponse,
    VoiceSessionResponse,
    VoiceSessionUpdate,
)
from app.services.language_service import resolve_language
from app.services.live_voice_service import (
    LiveSessionCoordinator,
    process_live_audio_chunk,
    set_session_status,
)
from app.utils.dependencies import get_current_user
from app.utils.security import decode_access_token

router = APIRouter(tags=["Voice Sessions & Live Conversation"])


def _to_session_response(
    session: VoiceSession, message_count: int
) -> VoiceSessionResponse:
    return VoiceSessionResponse(
        id=session.id,
        mode=session.mode,
        title=session.title,
        speaker_a_language=session.speaker_a_language,
        speaker_b_language=session.speaker_b_language,
        status=session.status,
        duration_seconds=session.duration_seconds,
        created_at=session.created_at,
        updated_at=session.updated_at,
        ended_at=session.ended_at,
        message_count=message_count,
    )


@router.post(
    "/api/voice/sessions",
    response_model=VoiceSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_voice_session(
    payload: VoiceSessionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lang_a = resolve_language(payload.speaker_a_language, allow_auto=False).name
    lang_b = resolve_language(payload.speaker_b_language, allow_auto=False).name
    title = (payload.title or "").strip() or f"{lang_a} ↔ {lang_b}"

    session = VoiceSession(
        id=str(uuid4()),
        user_id=current_user.id,
        mode=payload.mode,
        title=title,
        speaker_a_language=lang_a,
        speaker_b_language=lang_b,
        status="active",
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return _to_session_response(session, 0)


@router.get("/api/voice/sessions", response_model=VoiceSessionListResponse)
def list_voice_sessions(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    total = (
        db.query(func.count(VoiceSession.id))
        .filter(VoiceSession.user_id == current_user.id)
        .scalar()
        or 0
    )

    sessions = (
        db.query(VoiceSession)
        .filter(VoiceSession.user_id == current_user.id)
        .order_by(VoiceSession.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    session_ids = [s.id for s in sessions]
    counts_map: dict[str, int] = {}
    if session_ids:
        rows = (
            db.query(VoiceMessage.session_id, func.count(VoiceMessage.id))
            .filter(VoiceMessage.session_id.in_(session_ids))
            .group_by(VoiceMessage.session_id)
            .all()
        )
        counts_map = {sid: count for sid, count in rows}

    return VoiceSessionListResponse(
        items=[
            _to_session_response(s, counts_map.get(s.id, 0)) for s in sessions
        ],
        total=total,
    )


@router.get(
    "/api/voice/sessions/{session_id}",
    response_model=VoiceSessionDetailResponse,
)
def get_voice_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = (
        db.query(VoiceSession)
        .filter(
            VoiceSession.id == session_id,
            VoiceSession.user_id == current_user.id,
        )
        .first()
    )
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Voice session not found.",
        )

    messages = (
        db.query(VoiceMessage)
        .filter(VoiceMessage.session_id == session.id)
        .order_by(VoiceMessage.created_at.asc(), VoiceMessage.id.asc())
        .all()
    )

    return VoiceSessionDetailResponse(
        id=session.id,
        mode=session.mode,
        title=session.title,
        speaker_a_language=session.speaker_a_language,
        speaker_b_language=session.speaker_b_language,
        status=session.status,
        duration_seconds=session.duration_seconds,
        created_at=session.created_at,
        updated_at=session.updated_at,
        ended_at=session.ended_at,
        message_count=len(messages),
        messages=[VoiceMessageResponse.model_validate(m) for m in messages],
    )


@router.patch(
    "/api/voice/sessions/{session_id}",
    response_model=VoiceSessionResponse,
)
def update_voice_session(
    session_id: str,
    payload: VoiceSessionUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = (
        db.query(VoiceSession)
        .filter(
            VoiceSession.id == session_id,
            VoiceSession.user_id == current_user.id,
        )
        .first()
    )
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Voice session not found.",
        )

    if payload.speaker_a_language is not None:
        session.speaker_a_language = resolve_language(
            payload.speaker_a_language, allow_auto=False
        ).name
    if payload.speaker_b_language is not None:
        session.speaker_b_language = resolve_language(
            payload.speaker_b_language, allow_auto=False
        ).name
    if payload.duration_seconds is not None:
        session.duration_seconds = payload.duration_seconds
    if payload.status is not None:
        session.status = payload.status
        if payload.status == "ended" and not session.ended_at:
            session.ended_at = datetime.now(timezone.utc)

    db.add(session)
    db.commit()
    db.refresh(session)

    msg_count = (
        db.query(func.count(VoiceMessage.id))
        .filter(VoiceMessage.session_id == session.id)
        .scalar()
        or 0
    )
    return _to_session_response(session, msg_count)


@router.delete(
    "/api/voice/sessions/{session_id}",
    response_model=MessageResponse,
)
def delete_voice_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = (
        db.query(VoiceSession)
        .filter(
            VoiceSession.id == session_id,
            VoiceSession.user_id == current_user.id,
        )
        .first()
    )
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Voice session not found.",
        )

    db.delete(session)
    db.commit()
    return MessageResponse(message="Voice session deleted.", deleted_count=1)


@router.delete("/api/voice/sessions", response_model=MessageResponse)
def clear_voice_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    deleted = (
        db.query(VoiceSession)
        .filter(VoiceSession.user_id == current_user.id)
        .delete(synchronize_session=False)
    )
    db.commit()
    return MessageResponse(
        message="Voice session history cleared.",
        deleted_count=deleted,
    )


def _authenticate_websocket_token(
    token: str | None, db: Session
) -> User | None:
    if not token:
        return None
    try:
        payload = decode_access_token(token)
    except jwt.InvalidTokenError:
        return None

    jti = payload.get("jti")
    sub = payload.get("sub")
    if not jti or not sub:
        return None

    if db.query(RevokedToken.id).filter(RevokedToken.jti == jti).first():
        return None

    try:
        user_id = int(sub)
    except ValueError:
        return None

    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.is_active:
        return None
    return user


def _coerce_duration(value) -> int | None:
    if value is None:
        return None
    try:
        parsed = int(value)
        return max(0, min(parsed, 86400))
    except (TypeError, ValueError):
        return None


@router.websocket("/ws/voice/{session_id}")
async def voice_conversation_ws(
    websocket: WebSocket,
    session_id: str,
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    auth_header = websocket.headers.get("authorization", "")
    bearer_token = (
        auth_header.split(" ", 1)[1].strip()
        if auth_header.lower().startswith("bearer ")
        else token
    )

    try:
        user = _authenticate_websocket_token(bearer_token, db)
        if not user:
            await websocket.close(code=4001, reason="Unauthorized or expired token")
            return

        session = (
            db.query(VoiceSession)
            .filter(
                VoiceSession.id == session_id,
                VoiceSession.user_id == user.id,
            )
            .first()
        )
        if not session:
            await websocket.close(code=4004, reason="Voice session not found")
            return

        await websocket.accept()
        coordinator = LiveSessionCoordinator(session_id=session.id, user_id=user.id)
        coordinator.paused = session.status == "paused"

        await websocket.send_json(
            {
                "type": "session_ready",
                "session_id": session.id,
                "pipeline_mode": "near_real_time_chunked",
                "speaker_a_language": session.speaker_a_language,
                "speaker_b_language": session.speaker_b_language,
                "paused": coordinator.paused,
            }
        )

        while True:
            message = await websocket.receive_json()
            msg_type = message.get("type")

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if msg_type == "pause":
                coordinator.paused = True
                await set_session_status(
                    db,
                    session_id=session.id,
                    user_id=user.id,
                    status_value="paused",
                    duration_seconds=_coerce_duration(message.get("duration_seconds")),
                )
                await websocket.send_json(
                    {"type": "session_status", "status": "paused"}
                )
                continue

            if msg_type == "resume":
                coordinator.paused = False
                await set_session_status(
                    db,
                    session_id=session.id,
                    user_id=user.id,
                    status_value="active",
                )
                await websocket.send_json(
                    {"type": "session_status", "status": "active"}
                )
                continue

            if msg_type == "end":
                await set_session_status(
                    db,
                    session_id=session.id,
                    user_id=user.id,
                    status_value="ended",
                    duration_seconds=_coerce_duration(message.get("duration_seconds")),
                )
                await websocket.send_json(
                    {"type": "session_ended", "session_id": session.id}
                )
                await websocket.close(code=1000)
                return

            if msg_type == "audio_chunk":
                await websocket.send_json(
                    {
                        "type": "chunk_ack",
                        "seq": message.get("seq"),
                        "speaker": message.get("speaker"),
                    }
                )
                result_event = await process_live_audio_chunk(
                    coordinator=coordinator,
                    db=db,
                    payload=message,
                )
                await websocket.send_json(result_event)
                continue

            await websocket.send_json(
                {
                    "type": "error",
                    "detail": f"Unsupported WebSocket message type '{msg_type}'.",
                }
            )
    except WebSocketDisconnect:
        pass
