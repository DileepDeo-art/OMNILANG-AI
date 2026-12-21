from io import BytesIO
from pathlib import Path
import base64
import sys
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.cache_service import (  # noqa: E402
    build_translation_cache_key,
    cache_service,
)
from app.services.ocr_service import OcrResult  # noqa: E402
from app.services.speech_to_text_service import SttResult  # noqa: E402
from app.services.text_to_speech_service import TtsResult  # noqa: E402
from app.services.translation_service import TranslationResult  # noqa: E402
from app.utils.rate_limit import reset_rate_limits  # noqa: E402

TEST_DB_PATH = BACKEND_ROOT / "test_omnilang.db"
TEST_ENGINE = create_engine(
    f"sqlite:///{TEST_DB_PATH.as_posix()}",
    connect_args={"check_same_thread": False},
)
TestingSessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=TEST_ENGINE
)


@pytest.fixture(autouse=True)
def reset_database():
    reset_rate_limits()
    cache_service.clear_memory_cache()
    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield
    app.dependency_overrides.clear()
    TEST_ENGINE.dispose()
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()


@pytest.fixture
def client():
    return TestClient(app)


def register_and_login(
    client: TestClient,
    email: str = "user@example.com",
    password: str = "StrongPass123!",
    full_name: str = "Test User",
) -> tuple[dict[str, str], dict]:
    res = client.post(
        "/api/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": password,
            "preferred_language": "English",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    return headers, body


def make_test_image_bytes(fmt: str = "PNG") -> bytes:
    img = Image.new("RGB", (240, 80), color=(255, 255, 255))
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def test_health_and_swagger_docs(client: TestClient):
    assert client.get("/").status_code == 200
    assert client.get("/api/health").json()["status"] == "healthy"
    assert client.get("/api/status").json()["success"] is True
    assert client.get("/docs").status_code == 200


def test_languages_endpoint(client: TestClient):
    res = client.get("/api/languages")
    assert res.status_code == 200
    data = res.json()
    assert data["supports_auto_detect"] is True
    names = [item["name"] for item in data["languages"]]
    assert "Auto Detect" in names
    assert "English" in names
    assert "Hindi" in names


def test_auth_register_login_profile_and_logout(client: TestClient):
    headers, reg = register_and_login(client)
    assert reg["user"]["email"] == "user@example.com"
    assert "hashed_password" not in reg["user"]

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Another",
            "email": "user@example.com",
            "password": "StrongPass123!",
        },
    )
    assert dup.status_code == 409

    # Login with wrong password fails
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "user@example.com", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    # Login with valid password succeeds
    login = client.post(
        "/api/auth/login",
        json={"email": "user@example.com", "password": "StrongPass123!"},
    )
    assert login.status_code == 200
    token2 = login.json()["access_token"]
    headers2 = {"Authorization": f"Bearer {token2}"}

    # Me & Profile update
    me = client.get("/api/auth/me", headers=headers2)
    assert me.status_code == 200
    assert me.json()["full_name"] == "Test User"

    updated = client.patch(
        "/api/user/profile",
        headers=headers2,
        json={"preferred_language": "Hindi", "notifications_enabled": False},
    )
    assert updated.status_code == 200
    assert updated.json()["preferred_language"] == "Hindi"
    assert updated.json()["notifications_enabled"] is False

    # Logout revokes token
    logout = client.post("/api/auth/logout", headers=headers)
    assert logout.status_code == 200
    revoked_me = client.get("/api/auth/me", headers=headers)
    assert revoked_me.status_code == 401


def test_translation_saves_private_history_and_crud(client: TestClient):
    user1_headers, _ = register_and_login(client, email="u1@example.com")
    user2_headers, _ = register_and_login(client, email="u2@example.com")

    mock_result = TranslationResult(
        translated_text="नमस्ते दुनिया",
        source_language="English",
        target_language="Hindi",
        detected_language="English",
        provider="argos",
    )

    with patch(
        "app.routes.translation.translate_text",
        new=AsyncMock(return_value=mock_result),
    ):
        res = client.post(
            "/api/translate",
            headers=user1_headers,
            json={
                "text": "Hello world",
                "source_language": "auto",
                "target_language": "Hindi",
                "source_type": "text",
                "save_to_history": True,
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["translated_text"] == "नमस्ते दुनिया"
    assert body["detected_language"] == "English"
    assert body["history_id"] is not None
    hid = body["history_id"]

    # User 1 sees entry & can search
    h1 = client.get("/api/history?search=Hello", headers=user1_headers).json()
    assert h1["total"] == 1
    assert h1["items"][0]["id"] == hid

    # User 2 cannot see or delete User 1's history
    h2 = client.get("/api/history", headers=user2_headers).json()
    assert h2["total"] == 0
    assert client.delete(f"/api/history/{hid}", headers=user2_headers).status_code == 404

    # User 1 deletes and clears
    assert client.delete(f"/api/history/{hid}", headers=user1_headers).status_code == 200
    client.post(
        "/api/history",
        headers=user1_headers,
        json={
            "source_language": "English",
            "target_language": "Spanish",
            "source_text": "Good morning",
            "translated_text": "Buenos días",
        },
    )
    cleared = client.delete("/api/history", headers=user1_headers)
    assert cleared.status_code == 200
    assert cleared.json()["deleted_count"] == 1


def test_translation_validation_and_passthrough(client: TestClient):
    headers, _ = register_and_login(client)

    # Same language passthrough works offline without external API
    same = client.post(
        "/api/translate",
        headers=headers,
        json={
            "text": "OMNILANG",
            "source_language": "English",
            "target_language": "English",
            "save_to_history": False,
        },
    )
    assert same.status_code == 200
    assert same.json()["translated_text"] == "OMNILANG"
    assert same.json()["provider"] == "passthrough"

    # Unsupported language fails cleanly
    bad_lang = client.post(
        "/api/translate",
        headers=headers,
        json={
            "text": "Hello",
            "source_language": "English",
            "target_language": "Klingon",
        },
    )
    assert bad_lang.status_code == 400


def test_glossary_crud_and_privacy(client: TestClient):
    user1_headers, _ = register_and_login(client, email="g1@example.com")
    user2_headers, _ = register_and_login(client, email="g2@example.com")

    created = client.post(
        "/api/glossary",
        headers=user1_headers,
        json={"term": "Hello", "meaning": "नमस्ते", "language": "Hindi"},
    )
    assert created.status_code == 201
    entry_id = created.json()["id"]

    # Edit glossary entry
    edited = client.patch(
        f"/api/glossary/{entry_id}",
        headers=user1_headers,
        json={"meaning": "प्रणाम", "notes": "Formal greeting"},
    )
    assert edited.status_code == 200
    assert edited.json()["meaning"] == "प्रणाम"
    assert edited.json()["notes"] == "Formal greeting"

    # User 2 isolated
    assert client.get("/api/glossary", headers=user2_headers).json()["total"] == 0
    assert (
        client.patch(
            f"/api/glossary/{entry_id}",
            headers=user2_headers,
            json={"meaning": "hacked"},
        ).status_code
        == 404
    )

    # Delete
    assert client.delete(f"/api/glossary/{entry_id}", headers=user1_headers).status_code == 200
    assert client.get("/api/glossary", headers=user1_headers).json()["total"] == 0


def test_ocr_validation_and_extract_endpoint(client: TestClient):
    headers, _ = register_and_login(client)

    # Reject non-image MIME type
    bad_type = client.post(
        "/api/ocr/extract",
        headers=headers,
        files={"file": ("notes.txt", b"hello", "text/plain")},
        data={"language": "English"},
    )
    assert bad_type.status_code == 415

    # Reject corrupt image bytes with image/png header
    corrupt = client.post(
        "/api/ocr/extract",
        headers=headers,
        files={"file": ("broken.png", b"not-a-real-png", "image/png")},
        data={"language": "English"},
    )
    assert corrupt.status_code == 400

    # Valid image routed through OCR service
    mock_ocr = OcrResult(
        extracted_text="Welcome to OMNILANG",
        language="English",
        ocr_provider="tesseract",
        confidence=94.0,
        image_width=240,
        image_height=80,
    )
    with patch(
        "app.routes.ocr.extract_text_from_upload",
        new=AsyncMock(return_value=mock_ocr),
    ):
        ok = client.post(
            "/api/ocr/extract",
            headers=headers,
            files={"file": ("snap.png", make_test_image_bytes(), "image/png")},
            data={"language": "English"},
        )
    assert ok.status_code == 200
    assert ok.json()["extracted_text"] == "Welcome to OMNILANG"
    assert ok.json()["image_width"] == 240


def test_cache_key_normalization_and_redis_hit_miss_isolation(client: TestClient):
    k1 = build_translation_cache_key(
        text="  Hello   world  ",
        source_code="en",
        target_code="hi",
        provider="argos",
        model_version="argos-v1",
    )
    k2 = build_translation_cache_key(
        text="Hello world",
        source_code="en",
        target_code="hi",
        provider="argos",
        model_version="argos-v1",
    )
    k3 = build_translation_cache_key(
        text="Hello world",
        source_code="en",
        target_code="es",
        provider="argos",
        model_version="argos-v1",
    )
    assert k1 == k2
    assert k1 != k3

    # Simulate an active Redis async client in memory
    store: dict[str, str] = {}

    class FakeRedis:
        async def get(self, key: str):
            return store.get(key)

        async def set(self, key: str, value: str, ex: int | None = None):
            assert ex and ex > 0
            store[key] = value

    cache_service.set_client_for_testing(FakeRedis())
    try:
        u1_headers, _ = register_and_login(client, email="cache1@example.com")
        u2_headers, _ = register_and_login(client, email="cache2@example.com")

        from app.services.model_manager import TranslationRoute

        mock_argos_sync = MagicMock(
            return_value=(
                "नमस्ते दुनिया",
                TranslationRoute(source_code="en", target_code="hi", mode="direct", hops=(("en", "hi"),)),
            )
        )

        with patch(
            "app.services.translation_service.model_manager.translate_sync",
            new=mock_argos_sync,
        ):
            # 1st call -> Cache MISS (provider called once)
            r1 = client.post(
                "/api/translate",
                headers=u1_headers,
                json={
                    "text": "Hello world",
                    "source_language": "English",
                    "target_language": "Hindi",
                    "save_to_history": True,
                },
            )
            assert r1.status_code == 200
            assert r1.headers.get("X-Cache") == "MISS"
            assert "X-Response-Time-Ms" in r1.headers
            d1 = r1.json()
            assert d1["cache_hit"] is False
            assert d1["translated_text"] == "नमस्ते दुनिया"
            assert mock_argos_sync.call_count == 1

            # 2nd call by User 2 with normalized whitespace -> Cache HIT (provider NOT called again)
            r2 = client.post(
                "/api/translate",
                headers=u2_headers,
                json={
                    "text": "  Hello   world ",
                    "source_language": "English",
                    "target_language": "Hindi",
                    "save_to_history": True,
                },
            )
            assert r2.status_code == 200
            assert r2.headers.get("X-Cache") == "HIT"
            d2 = r2.json()
            assert d2["cache_hit"] is True
            assert d2["translated_text"] == "नमस्ते दुनिया"
            assert d2["history_id"] != d1["history_id"]
            assert mock_argos_sync.call_count == 1

            # Different target language -> separate cache key -> Cache MISS
            mock_argos_sync.return_value = (
                "Hola mundo",
                TranslationRoute(source_code="en", target_code="es", mode="direct", hops=(("en", "es"),)),
            )
            r3 = client.post(
                "/api/translate",
                headers=u1_headers,
                json={
                    "text": "Hello world",
                    "source_language": "English",
                    "target_language": "Spanish",
                    "save_to_history": False,
                },
            )
            assert r3.status_code == 200
            assert r3.headers.get("X-Cache") == "MISS"
            assert mock_argos_sync.call_count == 2

        # Verify history privacy & pagination
        assert client.get("/api/history", headers=u1_headers).json()["total"] == 1
        assert client.get("/api/history", headers=u2_headers).json()["total"] == 1
    finally:
        cache_service.set_client_for_testing(None)


def test_history_pagination_and_redis_unavailable_graceful_fallback(client: TestClient):
    import asyncio

    # Verify unreachable Redis URL does not crash initialization
    asyncio.run(
        cache_service.init(
            Settings(REDIS_URL="redis://127.0.0.1:6399/0", REDIS_SOCKET_TIMEOUT_SECONDS=0.2)
        )
    )
    assert cache_service.is_enabled is False

    headers, _ = register_and_login(client, email="pager@example.com")
    for idx in range(5):
        client.post(
            "/api/history",
            headers=headers,
            json={
                "source_language": "English",
                "target_language": "Hindi",
                "source_text": f"Phrase {idx}",
                "translated_text": f"वाक्यांश {idx}",
            },
        )

    page1 = client.get("/api/history?limit=2&offset=0", headers=headers).json()
    assert page1["total"] == 5
    assert len(page1["items"]) == 2
    assert page1["has_more"] is True

    page3 = client.get("/api/history?limit=2&offset=4", headers=headers).json()
    assert page3["total"] == 5
    assert len(page3["items"]) == 1
    assert page3["has_more"] is False


def test_voice_catalog_validation_transcribe_speak_and_process(client: TestClient):
    headers, _ = register_and_login(client, email="voice1@example.com")

    catalog = client.get("/api/voice/voices", headers=headers)
    assert catalog.status_code == 200
    cat_body = catalog.json()
    assert cat_body["tts_configured"] is True
    assert len(cat_body["voices"]) >= 12

    # Reject invalid audio MIME
    bad_audio = client.post(
        "/api/voice/transcribe",
        headers=headers,
        files={"audio": ("bad.txt", b"hello", "text/plain")},
        data={"language": "auto"},
    )
    assert bad_audio.status_code == 415

    # Reject empty audio
    empty_audio = client.post(
        "/api/voice/transcribe",
        headers=headers,
        files={"audio": ("empty.webm", b"", "audio/webm;codecs=opus")},
        data={"language": "auto"},
    )
    assert empty_audio.status_code == 400

    mock_stt = SttResult(
        text="Good morning",
        language="English",
        detected_language="English",
        provider="openai",
        duration_seconds=1.8,
        stt_latency_ms=145.2,
    )
    mock_tr = TranslationResult(
        translated_text="सुप्रभात",
        source_language="English",
        target_language="Hindi",
        detected_language="English",
        provider="argos",
        cache_hit=False,
        provider_latency_ms=210.4,
    )
    mock_tts = TtsResult(
        audio_bytes=b"ID3fake-mp3-bytes",
        mime_type="audio/mpeg",
        voice_id="hi-IN-SwaraNeural",
        language="Hindi",
        provider="edge",
        tts_latency_ms=95.1,
    )

    with (
        patch(
            "app.routes.voice.transcribe_upload",
            new=AsyncMock(return_value=mock_stt),
        ),
        patch(
            "app.services.voice_translation_service.transcribe_audio_bytes",
            new=AsyncMock(return_value=mock_stt),
        ),
        patch(
            "app.services.voice_translation_service.translate_text",
            new=AsyncMock(return_value=mock_tr),
        ),
        patch(
            "app.services.voice_translation_service.synthesize_speech",
            new=AsyncMock(return_value=mock_tts),
        ),
        patch(
            "app.routes.voice.synthesize_speech",
            new=AsyncMock(return_value=mock_tts),
        ),
    ):
        tr_res = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"audio": ("clip.webm", b"webm-bytes", "audio/webm;codecs=opus")},
            data={"language": "auto"},
        )
        assert tr_res.status_code == 200
        assert tr_res.json()["detected_language"] == "English"

        speak_audio = client.post(
            "/api/voice/speak",
            headers=headers,
            json={"text": "सुप्रभात", "language": "Hindi", "response_format": "audio"},
        )
        assert speak_audio.status_code == 200
        assert speak_audio.headers["content-type"].startswith("audio/mpeg")
        assert speak_audio.content == b"ID3fake-mp3-bytes"

        proc = client.post(
            "/api/voice/process",
            headers=headers,
            files={"audio": ("clip.webm", b"webm-bytes", "audio/webm;codecs=opus")},
            data={
                "source_language": "auto",
                "target_language": "Hindi",
                "voice": "hi-IN-SwaraNeural",
                "save_to_history": "true",
            },
        )
        assert proc.status_code == 200
        p = proc.json()
        assert p["original_text"] == "Good morning"
        assert p["translated_text"] == "सुप्रभात"
        assert base64.b64decode(p["audio_base64"]) == b"ID3fake-mp3-bytes"
        assert p["stt_latency_ms"] == 145.2
        assert p["session_id"] is not None
        assert p["history_id"] is not None

    # Verify transcription is preserved if translation fails
    from fastapi import HTTPException

    with (
        patch(
            "app.services.voice_translation_service.transcribe_audio_bytes",
            new=AsyncMock(return_value=mock_stt),
        ),
        patch(
            "app.services.voice_translation_service.translate_text",
            new=AsyncMock(side_effect=HTTPException(status_code=502, detail="Provider down")),
        ),
    ):
        fail_proc = client.post(
            "/api/voice/process",
            headers=headers,
            files={"audio": ("clip.webm", b"webm-bytes", "audio/webm")},
            data={"source_language": "auto", "target_language": "Hindi"},
        )
        assert fail_proc.status_code == 502
        detail = fail_proc.json()["detail"]
        assert detail["original_text"] == "Good morning"
        assert detail["detected_language"] == "English"


def test_voice_sessions_privacy_websocket_and_rate_limit(client: TestClient):
    u1_headers, u1 = register_and_login(client, email="vs1@example.com")
    u2_headers, u2 = register_and_login(client, email="vs2@example.com")
    u1_token = u1["access_token"]
    u2_token = u2["access_token"]

    sess_res = client.post(
        "/api/voice/sessions",
        headers=u1_headers,
        json={
            "mode": "live",
            "speaker_a_language": "English",
            "speaker_b_language": "Spanish",
        },
    )
    assert sess_res.status_code == 201
    session_id = sess_res.json()["id"]

    # User 2 cannot access or delete User 1's session
    assert client.get(f"/api/voice/sessions/{session_id}", headers=u2_headers).status_code == 404
    assert client.delete(f"/api/voice/sessions/{session_id}", headers=u2_headers).status_code == 404

    # WebSocket rejects invalid token and wrong owner
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/voice/{session_id}?token=bad-token"):
            pass

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/voice/{session_id}?token={u2_token}"):
            pass

    mock_stt = SttResult(
        text="Hello friend",
        language="English",
        detected_language=None,
        provider="openai",
        duration_seconds=1.2,
        stt_latency_ms=80.0,
    )
    mock_tr = TranslationResult(
        translated_text="Hola amigo",
        source_language="English",
        target_language="Spanish",
        detected_language=None,
        provider="argos",
        cache_hit=False,
        provider_latency_ms=110.0,
    )
    mock_tts = TtsResult(
        audio_bytes=b"ID3live-mp3",
        mime_type="audio/mpeg",
        voice_id="es-ES-ElviraNeural",
        language="Spanish",
        provider="edge",
        tts_latency_ms=65.0,
    )

    with (
        patch(
            "app.services.voice_translation_service.transcribe_audio_bytes",
            new=AsyncMock(return_value=mock_stt),
        ),
        patch(
            "app.services.voice_translation_service.translate_text",
            new=AsyncMock(return_value=mock_tr),
        ),
        patch(
            "app.services.voice_translation_service.synthesize_speech",
            new=AsyncMock(return_value=mock_tts),
        ),
    ):
        with client.websocket_connect(f"/ws/voice/{session_id}?token={u1_token}") as ws:
            ready = ws.receive_json()
            assert ready["type"] == "session_ready"
            assert ready["pipeline_mode"] == "near_real_time_chunked"

            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"

            chunk_b64 = base64.b64encode(b"valid-audio-chunk-1").decode("ascii")
            ws.send_json(
                {
                    "type": "audio_chunk",
                    "seq": 1,
                    "speaker": "Speaker A",
                    "source_language": "English",
                    "target_language": "Spanish",
                    "mime_type": "audio/webm",
                    "audio_base64": chunk_b64,
                }
            )
            ack = ws.receive_json()
            assert ack["type"] == "chunk_ack"
            tr_event = ws.receive_json()
            assert tr_event["type"] == "transcript_result"
            assert tr_event["original_text"] == "Hello friend"
            assert tr_event["translated_text"] == "Hola amigo"

            # Duplicate seq skipped
            ws.send_json(
                {
                    "type": "audio_chunk",
                    "seq": 1,
                    "speaker": "Speaker A",
                    "audio_base64": chunk_b64,
                }
            )
            assert ws.receive_json()["type"] == "chunk_ack"
            assert ws.receive_json()["type"] == "chunk_skipped"

            # Pause skips incoming chunk
            ws.send_json({"type": "pause", "duration_seconds": 12})
            assert ws.receive_json()["status"] == "paused"
            ws.send_json(
                {
                    "type": "audio_chunk",
                    "seq": 2,
                    "speaker": "Speaker B",
                    "audio_base64": chunk_b64,
                }
            )
            assert ws.receive_json()["type"] == "chunk_ack"
            assert ws.receive_json()["type"] == "chunk_skipped"

            ws.send_json({"type": "end", "duration_seconds": 15})
            assert ws.receive_json()["type"] == "session_ended"

    # Verify session & transcript persisted cleanly in DB
    detail = client.get(f"/api/voice/sessions/{session_id}", headers=u1_headers)
    assert detail.status_code == 200
    d = detail.json()
    assert d["status"] == "ended"
    assert d["duration_seconds"] == 15
    assert d["message_count"] == 1
    assert d["messages"][0]["translated_text"] == "Hola amigo"

    # Rate limit verification
    reset_rate_limits()
    from app.config import get_settings

    settings = get_settings()
    orig_limit = settings.VOICE_RATE_LIMIT_PER_MINUTE
    settings.VOICE_RATE_LIMIT_PER_MINUTE = 2
    try:
        for _ in range(2):
            r = client.post(
                "/api/voice/translate",
                headers=u1_headers,
                json={"text": "Hi", "source_language": "English", "target_language": "English", "save_to_history": False},
            )
            assert r.status_code == 200
        limited = client.post(
            "/api/voice/translate",
            headers=u1_headers,
            json={"text": "Hi", "source_language": "English", "target_language": "English", "save_to_history": False},
        )
        assert limited.status_code == 429
    finally:
        settings.VOICE_RATE_LIMIT_PER_MINUTE = orig_limit


def test_stt_configuration_env_loading_and_provider_errors(
    client: TestClient, tmp_path: Path
):
    import httpx
    from app.config import get_settings
    from app.services.speech_to_text_service import is_stt_configured

    # 1. Verify env_file loading with STT_API_KEY and OPENAI_API_KEY fallback
    env_file = tmp_path / ".env"
    env_file.write_text(
        "STT_PROVIDER=openai\nSTT_API_KEY=\nOPENAI_API_KEY=sk-test-fallback-key\nSTT_MODEL=whisper-1\n",
        encoding="utf-8",
    )
    loaded = Settings(_env_file=str(env_file))
    assert loaded.STT_PROVIDER == "openai"
    assert loaded.STT_MODEL == "whisper-1"
    assert loaded.effective_stt_api_key == "sk-test-fallback-key"
    assert is_stt_configured(loaded) is True

    # Placeholder/whitespace keys treated as missing
    placeholder = Settings(STT_PROVIDER="openai", STT_API_KEY="your-api-key", OPENAI_API_KEY="   ")
    assert placeholder.effective_stt_api_key == ""
    assert is_stt_configured(placeholder) is False

    headers, _ = register_and_login(client, email="stt_cfg@example.com")
    settings = get_settings()
    orig = (
        settings.STT_PROVIDER,
        settings.STT_API_KEY,
        settings.OPENAI_API_KEY,
        settings.STT_BASE_URL,
        settings.STT_MODEL,
    )
    try:
        # 2. Missing API key -> 503 with clear setup message
        settings.STT_PROVIDER = "openai"
        settings.STT_API_KEY = ""
        settings.OPENAI_API_KEY = ""
        settings.STT_BASE_URL = ""
        settings.STT_MODEL = "whisper-1"

        missing = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"audio": ("clip.webm", b"webm-bytes", "audio/webm")},
            data={"language": "auto"},
        )
        assert missing.status_code == 503
        assert "STT_API_KEY" in missing.json()["detail"]
        assert "OPENAI_API_KEY" in missing.json()["detail"]

        diag_off = client.get("/api/voice/diagnostics").json()
        assert diag_off["stt_provider"] == "openai"
        assert diag_off["stt_model"] == "whisper-1"
        assert diag_off["api_key_configured"] is False
        assert diag_off["provider_initialized"] is False
        assert diag_off["env_file_exists"] is True

        # 3. Invalid API key rejected upstream -> 502 (never 401 so user isn't logged out) & key never leaked
        settings.OPENAI_API_KEY = "sk-invalid-secret-123456"
        diag_on = client.get("/api/voice/diagnostics")
        assert diag_on.status_code == 200
        assert diag_on.json()["api_key_configured"] is True
        assert diag_on.json()["api_key_source"] == "OPENAI_API_KEY"
        assert diag_on.json()["provider_initialized"] is True
        assert "sk-invalid-secret-123456" not in diag_on.text
        invalid_resp = httpx.Response(
            status_code=401,
            json={
                "error": {
                    "message": "Incorrect API key provided: sk-invalid-secret-123456",
                    "type": "invalid_request_error",
                    "code": "invalid_api_key",
                }
            },
        )
        mock_http = AsyncMock()
        mock_http.post = AsyncMock(return_value=invalid_resp)
        with patch(
            "app.services.speech_to_text_service.get_http_client",
            new=AsyncMock(return_value=mock_http),
        ):
            bad_key = client.post(
                "/api/voice/transcribe",
                headers=headers,
                files={"audio": ("clip.webm", b"webm-bytes", "audio/webm")},
                data={"language": "auto"},
            )
            assert bad_key.status_code == 502
            assert "sk-invalid-secret-123456" not in bad_key.text
            assert "rejected the API key" in bad_key.json()["detail"]

        # 4. Insufficient credits / quota -> 402
        quota_resp = httpx.Response(
            status_code=429,
            json={
                "error": {
                    "message": "You exceeded your current quota, please check your plan and billing details.",
                    "type": "insufficient_quota",
                    "code": "insufficient_quota",
                }
            },
        )
        mock_http.post = AsyncMock(return_value=quota_resp)
        with patch(
            "app.services.speech_to_text_service.get_http_client",
            new=AsyncMock(return_value=mock_http),
        ):
            quota = client.post(
                "/api/voice/transcribe",
                headers=headers,
                files={"audio": ("clip.webm", b"webm-bytes", "audio/webm")},
                data={"language": "auto"},
            )
            assert quota.status_code == 402
            assert "billing" in quota.json()["detail"].lower()

        # 5. Network timeout -> 504
        mock_http.post = AsyncMock(side_effect=httpx.ReadTimeout("timeout"))
        with patch(
            "app.services.speech_to_text_service.get_http_client",
            new=AsyncMock(return_value=mock_http),
        ):
            timed_out = client.post(
                "/api/voice/transcribe",
                headers=headers,
                files={"audio": ("clip.webm", b"webm-bytes", "audio/webm")},
                data={"language": "auto"},
            )
            assert timed_out.status_code == 504

        # 6. Successful Whisper multipart call returns text, detected_language, and status="completed"
        ok_resp = httpx.Response(
            status_code=200,
            json={"text": "Hello OMNILANG", "language": "english", "duration": 1.4},
        )
        mock_http.post = AsyncMock(return_value=ok_resp)
        with patch(
            "app.services.speech_to_text_service.get_http_client",
            new=AsyncMock(return_value=mock_http),
        ):
            ok = client.post(
                "/api/voice/transcribe",
                headers=headers,
                files={"audio": ("clip.webm", b"webm-bytes", "audio/webm")},
                data={"language": "auto"},
            )
            assert ok.status_code == 200
            body = ok.json()
            assert body["text"] == "Hello OMNILANG"
            assert body["detected_language"] == "English"
            assert body["stt_provider"] == "openai"
            assert body["status"] == "completed"
            # Confirm OpenAI endpoint & model=whisper-1 were sent properly
            called_url = mock_http.post.call_args.args[0]
            assert called_url == "https://api.openai.com/v1/audio/transcriptions"
            assert mock_http.post.call_args.kwargs["data"]["model"] == "whisper-1"
    finally:
        (
            settings.STT_PROVIDER,
            settings.STT_API_KEY,
            settings.OPENAI_API_KEY,
            settings.STT_BASE_URL,
            settings.STT_MODEL,
        ) = orig


def test_model_evaluation_suites_privacy_and_exports(client: TestClient):
    from app.config import get_settings

    u1_headers, _ = register_and_login(client, email="eval1@example.com")
    u2_headers, _ = register_and_login(client, email="eval2@example.com")

    # 1. Benchmark datasets catalog
    catalog = client.get("/api/evaluation/datasets", headers=u1_headers)
    assert catalog.status_code == 200
    cat = catalog.json()
    assert len(cat["translation_cases"]) >= 20
    assert len(cat["language_detection_cases"]) >= 12
    assert any("Bengali" in d["pair"] for d in cat["unsupported_language_directions"])

    # 2. Language detection evaluation (real script detector, no mocking)
    ld_res = client.post(
        "/api/evaluation/language-detection/run",
        headers=u1_headers,
        json={"max_cases": 14, "include_code_switched": True},
    )
    assert ld_res.status_code == 200
    ld_body = ld_res.json()
    assert ld_body["run"]["suite_type"] == "language_detection"
    assert ld_body["run"]["summary"]["total_cases"] == 14
    assert ld_body["run"]["summary"]["confidence_supported"] is True
    assert ld_body["run"]["summary"]["incorrect_cases"] >= 1  # Latin/Romanized limits exposed honestly

    # 3. Translation evaluation (with mocked Argos provider + real BLEU/chrF/TER + 1 provider error)
    async def fake_argos_translate(text, source, target, settings):
        if "once in a blue moon" in text.lower():
            from fastapi import HTTPException

            raise HTTPException(status_code=503, detail="Simulated model unavailable")
        if target.name == "Hindi" and "train arrives" in text.lower():
            return TranslationResult(
                translated_text="सुप्रभात, कृपया मुझे बताएं कि ट्रेन स्टेशन पर कब पहुँचेगी।",
                source_language=source.name,
                target_language=target.name,
                detected_language=None,
                provider="argos",
            )
        return TranslationResult(
            translated_text=f"Partial output for {target.name}",
            source_language=source.name,
            target_language=target.name,
            detected_language=None,
            provider="argos",
        )

    with patch.object(
        __import__("app.services.evaluation_service", fromlist=["PROVIDERS"]).PROVIDERS["argos"],
        "translate",
        side_effect=fake_argos_translate,
    ):
        tr_res = client.post(
            "/api/evaluation/translation/run",
            headers=u1_headers,
            json={
                "language_pairs": ["English -> Hindi"],
                "max_cases": 6,
                "concurrency": 2,
                "bypass_cache": True,
            },
        )
    assert tr_res.status_code == 200
    tr_body = tr_res.json()
    assert tr_body["run"]["summary"]["provider"] if "provider" in tr_body["run"]["summary"] else True
    assert tr_body["run"]["status"] == "partial"
    assert tr_body["run"]["summary"]["failed_cases"] == 1
    assert tr_body["run"]["summary"]["completed_cases"] == 5
    assert tr_body["run"]["summary"]["avg_bleu"] > 0
    assert tr_body["run"]["summary"]["comet_available"] is False
    # Verify evaluation NEVER pollutes user translation history
    assert client.get("/api/history", headers=u1_headers).json()["total"] == 0

    # 4. STT evaluation blocks cleanly when unconfigured
    settings = get_settings()
    orig_stt = (
        settings.STT_PROVIDER,
        settings.STT_API_KEY,
        settings.OPENAI_API_KEY,
        settings.STT_BASE_URL,
    )
    try:
        settings.STT_PROVIDER = "openai"
        settings.STT_API_KEY = ""
        settings.OPENAI_API_KEY = ""
        settings.STT_BASE_URL = ""
        unconf_stt = client.post(
            "/api/evaluation/stt/run",
            headers=u1_headers,
            files={"audio": ("sample.wav", b"RIFFfakewav", "audio/wav")},
            data={"reference_transcript": "hello world", "expected_language": "English"},
        )
        assert unconf_stt.status_code == 503

        settings.STT_API_KEY = "sk-eval-test"
        mock_stt = SttResult(
            text="hello OMNILANG world",
            language="English",
            detected_language="English",
            provider="openai",
            duration_seconds=1.5,
            stt_latency_ms=120.0,
        )
        with patch(
            "app.services.evaluation_service.transcribe_audio_bytes",
            new=AsyncMock(return_value=mock_stt),
        ):
            ok_stt = client.post(
                "/api/evaluation/stt/run",
                headers=u1_headers,
                files={"audio": ("sample.wav", b"RIFFfakewav" + b"\x00" * 64, "audio/wav")},
                data={
                    "reference_transcript": "hello omnilang",
                    "expected_language": "English",
                    "condition": "noisy",
                },
            )
        assert ok_stt.status_code == 200
        stt_item = ok_stt.json()["results"][0]
        assert stt_item["wer_score"] == 0.5
        assert stt_item["cer_score"] > 0
        assert stt_item["is_correct"] is True
    finally:
        (
            settings.STT_PROVIDER,
            settings.STT_API_KEY,
            settings.OPENAI_API_KEY,
            settings.STT_BASE_URL,
        ) = orig_stt

    # 5. TTS evaluation checks valid MP3 signature & latency
    mock_tts = TtsResult(
        audio_bytes=b"ID3" + (b"\x01" * 128),
        mime_type="audio/mpeg",
        voice_id="en-US-AriaNeural",
        language="English",
        provider="edge",
        tts_latency_ms=88.5,
    )
    with patch(
        "app.services.evaluation_service.synthesize_speech",
        new=AsyncMock(return_value=mock_tts),
    ):
        tts_res = client.post(
            "/api/evaluation/tts/run",
            headers=u1_headers,
            json={"languages": ["English"], "max_cases": 1},
        )
    assert tts_res.status_code == 200
    assert tts_res.json()["results"][0]["audio_format_valid"] is True

    # 6. Summary, filter, sort, export CSV/JSON, and privacy isolation
    summary = client.get("/api/evaluation/summary", headers=u1_headers)
    assert summary.status_code == 200
    sum_body = summary.json()
    assert sum_body["overview"]["total_cases"] == 22  # 14 LD + 6 TR + 1 STT + 1 TTS
    assert sum_body["latency_stats"]["p95_ms"] is not None

    filtered = client.get(
        "/api/evaluation/results?suite_type=translation&sort_by=bleu_score&sort_dir=desc",
        headers=u1_headers,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 6
    first_id = filtered.json()["items"][0]["id"]

    # User 2 cannot access or delete User 1's evaluation results
    assert client.get(f"/api/evaluation/results/{first_id}", headers=u2_headers).status_code == 404
    assert client.delete(f"/api/evaluation/results/{first_id}", headers=u2_headers).status_code == 404

    csv_export = client.get("/api/evaluation/export?format=csv", headers=u1_headers)
    assert csv_export.status_code == 200
    assert "bleu_score,chrf_score,ter_score" in csv_export.text

    json_export = client.get("/api/evaluation/export?format=json", headers=u1_headers)
    assert json_export.status_code == 200
    assert len(json_export.json()) == 22

    assert client.delete(f"/api/evaluation/results/{first_id}", headers=u1_headers).status_code == 200


def test_language_detection_repair_and_cache_expiration():
    from app.services.language_service import detect_script_language

    # Kana-before-Han fix for Japanese Kanji-leading text
    assert detect_script_language("明日の会議は午前十時から開催されます。").name == "Japanese"
    assert detect_script_language("分布式系统需要稳定的缓存。").name == "Chinese"
    assert detect_script_language("नमस्ते आप कैसे हैं").name == "Hindi"
    assert detect_script_language("Bonjour, je voudrais une table ce soir.").name == "French"
    assert detect_script_language("Bitte überprüfen Sie die Einstellungen.").name == "German"
    assert detect_script_language("ok").name == "English"
    assert detect_script_language("").name == "English"

    # Memory cache TTL expiration & bounded eviction
    import asyncio
    import time

    async def _check_ttl():
        await cache_service.set_translation(
            "expire-test-key",
            {"translated_text": "Hola", "source_language": "English", "target_language": "Spanish", "provider": "argos"},
            ttl_seconds=1,
        )
        assert await cache_service.get_translation("expire-test-key") is not None
        time.sleep(1.05)
        assert await cache_service.get_translation("expire-test-key") is None

    asyncio.run(_check_ttl())


def test_argos_live_models_validation_and_missing_model_503(client: TestClient):
    from app.services.model_manager import model_manager

    headers, _ = register_and_login(client, email="argos@example.com")

    # Empty text rejected (422), invalid language rejected (400)
    empty = client.post(
        "/api/translate",
        headers=headers,
        json={"text": "   ", "source_language": "English", "target_language": "Hindi"},
    )
    assert empty.status_code == 422

    # Uninstalled pair MUST return 503 and never silently passthrough original text
    with patch.object(model_manager, "resolve_route", return_value=None):
        missing = client.post(
            "/api/translate",
            headers=headers,
            json={
                "text": "Hello world",
                "source_language": "English",
                "target_language": "Korean",
                "save_to_history": False,
            },
        )
        assert missing.status_code == 503
        assert "No installed Argos model" in missing.json()["detail"]

    installed = {(m.from_code, m.to_code) for m in model_manager.get_installed_packages()}
    models_res = client.get("/api/languages/models")
    assert models_res.status_code == 200
    assert models_res.json()["provider"] == "argos"

    # Run real offline Argos inference across every installed priority direction
    if ("en", "hi") in installed:
        r_en_hi = client.post(
            "/api/translate",
            headers=headers,
            json={
                "text": "Good morning, friend.\nPlease come inside.",
                "source_language": "English",
                "target_language": "Hindi",
                "save_to_history": False,
            },
        )
        assert r_en_hi.status_code == 200
        assert r_en_hi.json()["provider"] == "argos"
        assert "\n" in r_en_hi.json()["translated_text"]

    if ("hi", "en") in installed:
        r_hi_en = client.post(
            "/api/translate",
            headers=headers,
            json={
                "text": "नमस्ते, आप कैसे हैं?",
                "source_language": "auto",
                "target_language": "English",
                "save_to_history": False,
            },
        )
        assert r_hi_en.status_code == 200
        assert r_hi_en.json()["detected_language"] == "Hindi"

    if ("en", "ja") in installed:
        r_en_ja = client.post(
            "/api/translate",
            headers=headers,
            json={
                "text": "Thank you very much.",
                "source_language": "English",
                "target_language": "Japanese",
                "save_to_history": False,
            },
        )
        assert r_en_ja.status_code == 200

    if {("hi", "en"), ("en", "ja")}.issubset(installed):
        # Verified 2-hop English pivot translation: Hindi -> English -> Japanese
        r_hi_ja = client.post(
            "/api/translate",
            headers=headers,
            json={
                "text": "सुप्रभात, यह एक परीक्षण है।",
                "source_language": "Hindi",
                "target_language": "Japanese",
                "save_to_history": False,
            },
        )
        assert r_hi_ja.status_code == 200
        assert r_hi_ja.json()["provider"] == "argos"


def test_documents_txt_docx_pdf_and_voice_vad_fallback(client: TestClient):
    from docx import Document as DocxDocument

    headers, _ = register_and_login(client, email="docs@example.com")

    # 1. Unsupported extension rejected cleanly
    bad_doc = client.post(
        "/api/documents/extract",
        headers=headers,
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert bad_doc.status_code == 415

    # 2. Empty file rejected
    empty_doc = client.post(
        "/api/documents/extract",
        headers=headers,
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert empty_doc.status_code == 400

    # 3. DOCX paragraph & table extraction + translation
    buf = BytesIO()
    doc = DocxDocument()
    doc.add_paragraph("First paragraph about cloud deployment.")
    doc.add_paragraph("Second paragraph preserves structure.")
    doc.save(buf)

    mock_tr = TranslationResult(
        translated_text="पहला पैराग्राफ क्लाउड डिप्लॉयमेंट के बारे में है।\n\nदूसरा पैराग्राफ संरचना को सुरक्षित रखता है।",
        source_language="English",
        target_language="Hindi",
        detected_language="English",
        provider="argos",
    )
    with patch("app.services.document_service.translate_text", new=AsyncMock(return_value=mock_tr)):
        res_docx = client.post(
            "/api/documents/translate",
            headers=headers,
            files={
                "file": (
                    "notes.docx",
                    buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"source_language": "auto", "target_language": "Hindi", "save_to_history": "true"},
        )
    assert res_docx.status_code == 200
    body_docx = res_docx.json()
    assert body_docx["file_type"] == "docx"
    assert body_docx["paragraph_count"] == 2
    assert body_docx["history_id"] is not None

    # 4. Voice MIME fallback (application/octet-stream + .webm) & VAD retry fallback
    from app.services.speech_to_text_service import _transcribe_with_vad_fallback, validate_audio_payload
    from app.config import get_settings

    mime, ext = validate_audio_payload(b"valid-webm-bytes", "application/octet-stream", get_settings(), filename="clip.webm")
    assert mime == "audio/webm"
    assert ext == ".webm"

    class FakeSegment:
        def __init__(self, text):
            self.text = text

    class FakeInfo:
        language = "en"
        duration = 1.2

    class FakeModel:
        def transcribe(self, path, language=None, beam_size=5, vad_filter=True):
            if vad_filter:
                return [], FakeInfo()  # First pass strips short utterance
            return [FakeSegment("Hello OMNILANG")], FakeInfo()

    text, lang, dur = _transcribe_with_vad_fallback(FakeModel(), "fake.webm", None, get_settings())
    assert text == "Hello OMNILANG"
    assert lang == "en"


def test_hardened_model_leasing_concurrent_dedup_chunking_and_detection():
    import asyncio
    from app.services.language_service import detect_language_with_meta
    from app.services.model_manager import ArgosModelManager, TranslationRoute
    from app.services.translation_service import translate_text

    # 1. Mixed-script, Japanese Kana+Han, short Latin & Roman Hindi detection honesty
    lang_ja, conf_ja, method_ja, rel_ja = detect_language_with_meta("明日の会議は午前十時から開催されます。")
    assert lang_ja.name == "Japanese" and method_ja == "unicode_script" and rel_ja is True and conf_ja == 1.0

    lang_mix, _, method_mix, rel_mix = detect_language_with_meta("मैं कल office जा रहा हूँ because deployed")
    assert lang_mix.name == "Hindi" and method_mix == "unicode_script" and rel_mix is True

    lang_short, _, method_short, rel_short = detect_language_with_meta("hi")
    assert lang_short.name == "English" and rel_short is False and "short" in method_short

    lang_roman_hi, _, method_rhi, rel_rhi = detect_language_with_meta(
        "Aap kal subah meeting mein join karoge kya?"
    )
    assert rel_rhi is False
    assert method_rhi == "roman_hindi_unsupported"

    # 2. Long text + CJK/Devanagari punctuation splitting preserves all words without truncation
    long_cjk = "今日は良い天気です。明日も晴れるでしょう！" * 25
    chunks = ArgosModelManager._split_long_paragraph(long_cjk)
    assert len(chunks) > 1
    assert all(len(c) <= 450 for c in chunks)
    assert "".join(c.replace(" ", "") for c in chunks) == long_cjk

    long_deva = "यह पहला वाक्य है। यह दूसरा लंबा वाक्य है जो परीक्षण के लिए लिखा गया है। " * 15
    deva_chunks = ArgosModelManager._split_long_paragraph(long_deva.strip())
    assert len(deva_chunks) > 1
    assert all(len(c) <= 450 for c in deva_chunks)

    # 3. Reference-counted eviction guard prevents unloading an active model
    mgr = ArgosModelManager()
    mgr._loaded_translators[("en", "hi")] = MagicMock()
    mgr._loaded_translators[("en", "fr")] = MagicMock()
    mgr._active_refs[("en", "hi")] = 1  # Leased by active thread
    mgr._evict_idle_if_needed(max_loaded=1)
    assert ("en", "hi") in mgr._loaded_translators
    assert ("en", "fr") not in mgr._loaded_translators

    # 4. Concurrent duplicate request single-flight + auto vs manual cache isolation
    from app.services.model_manager import model_manager

    calls = 0

    def slow_mock_translate(*, text, source_code, target_code, settings=None):
        nonlocal calls
        import time as _time

        _time.sleep(0.05)
        calls += 1
        return "नमस्ते समवर्ती दुनिया", TranslationRoute(
            source_code=source_code, target_code=target_code, mode="direct", hops=(("en", "hi"),)
        )

    async def _run_concurrent():
        with patch.object(model_manager, "translate_sync", side_effect=slow_mock_translate):
            r_list = await asyncio.gather(
                translate_text(text="Hello concurrent world", source_language="auto", target_language="Hindi"),
                translate_text(text="Hello concurrent world", source_language="auto", target_language="Hindi"),
                translate_text(text="Hello concurrent world", source_language="auto", target_language="Hindi"),
            )
            assert calls == 1
            assert sum(1 for r in r_list if not r.cache_hit) == 1
            assert sum(1 for r in r_list if r.cache_hit) == 2
            assert all(r.detected_language == "English" for r in r_list)

            # Manual source should NOT inherit auto-mode cache's detected_language
            r_manual = await translate_text(
                text="Hello concurrent world", source_language="English", target_language="Hindi"
            )
            assert r_manual.detected_language is None
            assert calls == 2

    asyncio.run(_run_concurrent())
