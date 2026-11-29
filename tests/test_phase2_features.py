"""Tests for Phase 2 features: EXIF-stripped vision, voice STT/TTS, and card generation."""

from __future__ import annotations

import base64
import io

import httpx
import pytest
from PIL import Image

from app.api.deps import build_container
from app.core.config import Settings
from app.main import create_app


def _make_jpeg_with_exif() -> bytes:
    """Create a synthetic JPEG carrying GPS/EXIF metadata to verify stripping."""
    img = Image.new("RGB", (1600, 1200), color=(120, 140, 160))
    exif = Image.Exif()
    exif[271] = "TestPhoneMaker"  # Make
    exif[272] = "TestModel"  # Model
    exif[34853] = {1: "N", 2: (28.0, 36.0, 0.0)}  # GPSInfo
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_phase2_vision_exif_stripping_and_bad_uploads() -> None:
    """Vision strips EXIF/GPS, downscales images, and rejects invalid/oversized files."""
    settings = Settings(demo_mode=True, max_upload_bytes=1024 * 1024, max_image_dimension=512)
    container = build_container(settings)
    app = create_app(settings, container=container)

    jpeg_with_exif = _make_jpeg_with_exif()
    clean_bytes, clean_mime = container.vision_service.sanitize_and_downscale(
        jpeg_with_exif, "image/jpeg"
    )
    assert clean_mime == "image/jpeg"
    with Image.open(io.BytesIO(clean_bytes)) as clean_img:
        assert max(clean_img.size) <= 512
        assert len(clean_img.getexif()) == 0

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.post(
            "/api/v1/vision/analyze",
            files={"file": ("room.jpg", jpeg_with_exif, "image/jpeg")},
            data={"note": "bedroom window gap", "location": "Delhi"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["exif_stripped"] is True
        assert len(body["findings"]) >= 1

        # Reject fake executable disguised as PNG
        bad_resp = await client.post(
            "/api/v1/vision/analyze",
            files={"file": ("bad.png", b"MZ-not-a-real-image", "image/png")},
        )
        assert bad_resp.status_code == 400


@pytest.mark.asyncio
async def test_phase2_voice_and_shareable_card_generation() -> None:
    """Voice STT/TTS and branded PNG card endpoints return valid responses."""
    settings = Settings(demo_mode=True)
    app = create_app(settings, container=build_container(settings))

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        stt_resp = await client.post(
            "/api/v1/voice/transcribe",
            files={"file": ("q.wav", b"RIFF0000WAVEfmt ", "audio/wav")},
            data={"language_hint": "hi"},
        )
        assert stt_resp.status_code == 200
        assert stt_resp.json()["detected_language"] == "hi"
        assert len(stt_resp.json()["transcript"]) > 5

        for mime_hdr, fname in (
            ("audio/webm;codecs=opus", "voice.webm"),
            ("audio/ogg;codecs=opus", "voice.ogg"),
            ("audio/mp4;codecs=mp4a.40.2", "voice.mp4"),
        ):
            codec_resp = await client.post(
                "/api/v1/voice/transcribe",
                files={"file": (fname, b"dummy-audio-stream", mime_hdr)},
                data={"language_hint": "ml"},
            )
            assert codec_resp.status_code == 200
            assert codec_resp.json()["detected_language"] == "ml"

        bad_audio = await client.post(
            "/api/v1/voice/transcribe",
            files={"file": ("bad.txt", b"hello", "text/plain")},
        )
        assert bad_audio.status_code == 400

        tts_resp = await client.post(
            "/api/v1/voice/speak",
            json={"text": "सुबह बाहर न जाएं।", "language": "hi"},
        )
        assert tts_resp.status_code == 200
        tts_json = tts_resp.json()
        assert tts_json["language"] == "hi"
        assert tts_json["unavailable_reason"] is not None

        # Also test PNG card renders distinct band accent color for Good vs Severe
        good_card = await client.post(
            "/api/v1/plan/card",
            json={
                "location": "London",
                "aqi": 38,
                "headline": "Air is clean today.",
                "top_actions": ["Ventilate naturally"],
                "impact_summary": "Low exposure today",
                "language": "en",
            },
        )
        assert good_card.status_code == 200
        good_bytes = base64.b64decode(good_card.json()["image_base64"])
        with Image.open(io.BytesIO(good_bytes)) as good_img:
            assert good_img.getpixel((10, 10)) == (15, 81, 50)

        card_resp = await client.post(
            "/api/v1/plan/card",
            json={
                "location": "Rohini, Delhi",
                "aqi": 430,
                "headline": "Skip morning walk and run filtration indoors.",
                "top_actions": [
                    "Stay indoors 06:00-10:00",
                    "Ventilate briefly 13:00-16:00",
                    "Wear N95 outside",
                ],
                "impact_summary": "~72% lower PM2.5 exposure | 12.6 kg CO2/week saved",
                "language": "en",
            },
        )
        assert card_resp.status_code == 200
        card_data = card_resp.json()
        assert card_data["tagline"] == "BreatheRoute: plan your family's cleaner-air day."
        assert card_data["mime_type"] == "image/png"
        decoded = base64.b64decode(card_data["image_base64"])
        with Image.open(io.BytesIO(decoded)) as card_img:
            assert card_img.size == (960, 540)
            assert card_img.getpixel((10, 10)) == (107, 29, 79)  # Severe maroon/purple header


@pytest.mark.asyncio
async def test_voice_speak_returns_audio_when_tts_available() -> None:
    """Verify /api/v1/voice/speak returns base64 audio when LLM TTS succeeds."""
    from app.llm.client import MockLLMClient

    class FakeTTSLLM(MockLLMClient):
        async def synthesize_speech(self, *, text: str, language):  # type: ignore[override]
            return b"RIFFfakewav", "audio/wav", "gemini_tts"

    settings = Settings(demo_mode=True)
    app = create_app(settings, container=build_container(settings, llm_client=FakeTTSLLM()))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        res = await client.post(
            "/api/v1/voice/speak",
            json={"text": "नमस्ते", "language": "hi"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["language"] == "hi"
        assert data["audio_base64"] is not None
        assert data["generation_mode"] == "gemini_tts"


@pytest.mark.asyncio
async def test_voice_speak_handles_long_daily_plan_and_gtts_for_all_languages(
    monkeypatch,
) -> None:
    """Long Daily Plans (>1500 chars) avoid 422 and gTTS synthesizes audio/mpeg when offline."""
    from app.models.profile import Language
    from app.services.voice import VoiceService

    settings = Settings(demo_mode=False, gemini_api_key="fake-key")
    container = build_container(settings)

    long_plan_text = "சுத்தமான காற்று வழிகாட்டுதல். " * 140  # > 3600 chars (< 5000 cap)
    assert len(long_plan_text) > 1500
    chunks = VoiceService._split_tts_chunks(long_plan_text)
    assert len(chunks) > 1
    assert all(len(ch) <= 380 for ch in chunks)
    # Verify parallel _render_gtts_mp3 stitches chunk bytes via _fetch_gtts_chunk
    seen_chunks: list[str] = []
    with monkeypatch.context() as mp_ctx:
        mp_ctx.setattr(
            VoiceService,
            "_fetch_gtts_chunk",
            staticmethod(
                lambda chunk, lang_code: (seen_chunks.append(chunk) or f"[{lang_code}]".encode())
            ),
        )
        merged = VoiceService._render_gtts_mp3(long_plan_text, "ta")
    assert len(seen_chunks) == len(chunks)
    assert merged == b"[ta]" * len(chunks)

    async def no_gemini_audio(*, text: str, language: Language):
        return None, "audio/wav", "gemini_tts_unavailable"

    monkeypatch.setattr(container.llm_client, "synthesize_speech", no_gemini_audio)
    monkeypatch.setattr(
        container.voice_service,
        "_render_gtts_mp3",
        lambda text, lang_code: f"ID3-{lang_code}-{len(text)}".encode(),
    )

    app = create_app(settings, container=container)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        for lang in ("en", "hi", "ta", "te", "mr", "ml"):
            payload_text = long_plan_text if lang == "ta" else "Clean air guidance sample."
            resp = await client.post(
                "/api/v1/voice/speak",
                json={"text": payload_text, "language": lang},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["mime_type"] == "audio/mpeg"
            assert body["generation_mode"] == "gtts"
            assert body["unavailable_reason"] is None
            assert base64.b64decode(body["audio_base64"]).startswith(f"ID3-{lang}-".encode())

        # Second identical call hits VoiceService._speak_cache cleanly
        cached_resp = await client.post(
            "/api/v1/voice/speak",
            json={"text": "Clean air guidance sample.", "language": "ml"},
        )
        assert cached_resp.status_code == 200
        assert cached_resp.json()["generation_mode"] == "gtts"


def test_fetch_gtts_chunk_uses_pooled_fast_endpoint_when_200(monkeypatch) -> None:
    """_fetch_gtts_chunk returns fast keep-alive MP3 bytes when endpoint succeeds."""
    from app.services import voice as voice_mod

    class FakeResp:
        status_code = 200
        content = b"ID3fastmp3"

    monkeypatch.setattr(voice_mod._TTS_HTTP_CLIENT, "get", lambda *a, **kw: FakeResp())
    assert voice_mod.VoiceService._fetch_gtts_chunk("வணக்கம்", "ta") == b"ID3fastmp3"


@pytest.mark.asyncio
async def test_card_renders_all_six_languages_without_missing_glyphs() -> None:
    """Every supported language card renders cleanly using bundled Noto fonts."""
    from app.models.profile import Language
    from app.services.card import find_missing_glyphs, get_font_path

    samples: dict[Language, tuple[str, str, str]] = {
        Language.EN: (
            "Stay indoors this morning.",
            "Ventilate 13:00-16:00",
            "28% lower exposure",
        ),
        Language.HI: (
            "आज सुबह घर के अंदर रहें।",
            "दोपहर 13:00-16:00 वेंटिलेशन",
            "28% कम एक्सपोज़र",
        ),
        Language.TA: (
            "இன்று காலை வீட்டிற்குள் இருங்கள்.",
            "மதியம் 13:00-16:00 காற்றோட்டம்",
            "28% குறைந்த பாதிப்பு",
        ),
        Language.TE: (
            "ఈ ఉదయం ఇంట్లోనే ఉండండి.",
            "మధ్యాహ్నం 13:00-16:00 వెంటిలేషన్",
            "28% తక్కువ ప్రభావం",
        ),
        Language.MR: (
            "आज सकाळी घरातच राहा.",
            "दुपारी 13:00-16:00 व्हेंटिलेशन",
            "28% कमी धोका",
        ),
        Language.ML: (
            "ഇന്ന് രാവിലെ വീടിനുള്ളിൽ തുടരുക.",
            "ഉച്ചയ്ക്ക് 13:00-16:00 വായുസഞ്ചാരം",
            "28% കുറഞ്ഞ അപകടം",
        ),
    }

    settings = Settings(demo_mode=True)
    app = create_app(settings, container=build_container(settings))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        for lang, (headline, action, impact) in samples.items():
            font_path = get_font_path(lang)
            assert font_path.is_file()
            assert find_missing_glyphs(font_path, f"{headline} {action} {impact}") == []

            resp = await client.post(
                "/api/v1/plan/card",
                json={
                    "location": "Delhi-NCR",
                    "aqi": 350,
                    "headline": headline,
                    "top_actions": [action],
                    "impact_summary": impact,
                    "language": lang.value,
                },
            )
            assert resp.status_code == 200
            raw_png = base64.b64decode(resp.json()["image_base64"])
            with Image.open(io.BytesIO(raw_png)) as rendered:
                assert rendered.size == (960, 540)
