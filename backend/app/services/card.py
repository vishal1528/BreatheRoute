"""Branded shareable Clean Air Plan card image generator with Noto fonts & shaping."""

from __future__ import annotations

import base64
import io
import struct
import textwrap
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

from app.core.config import APP_TAGLINE, APP_TAGLINES_BY_LANG, FONTS_DIR
from app.core.security import sanitize_user_text
from app.llm.client import LLMClient
from app.models.aqi import AQIBand
from app.models.plan import PlanCardRequest, PlanCardResponse
from app.models.profile import Language
from app.services.aqi import classify_aqi_band

_FONT_FILE_BY_LANG: dict[Language, str] = {
    Language.EN: "NotoSans-Regular.ttf",
    Language.HI: "NotoSansDevanagari-Regular.ttf",
    Language.MR: "NotoSansDevanagari-Regular.ttf",
    Language.TA: "NotoSansTamil-Regular.ttf",
    Language.TE: "NotoSansTelugu-Regular.ttf",
    Language.ML: "NotoSansMalayalam-Regular.ttf",
}

_CARD_STRINGS_BY_LANG: dict[Language, tuple[str, str, str, str]] = {
    Language.EN: (
        "Clean Air Plan",
        "TODAY'S PRIORITY ACTIONS:",
        "IMPACT:",
        "General guidance, not medical advice.",
    ),
    Language.HI: (
        "क्लीन एयर प्लान",
        "आज के प्रमुख कदम:",
        "प्रभाव:",
        "यह सामान्य जानकारी है, चिकित्सीय सलाह नहीं।",
    ),
    Language.TA: (
        "சுத்தமான காற்று திட்டம்",
        "இன்றைய முக்கிய நடவடிக்கைகள்:",
        "தாக்கம்:",
        "பொதுவான வழிகாட்டுதல் மட்டுமே, மருத்துவ ஆலோசனை அல்ல.",
    ),
    Language.TE: (
        "స్వచ్ఛమైన గాలి ప్రణాళిక",
        "ఈ రోజు ముఖ్య చర్యలు:",
        "ప్రభావం:",
        "సాధారణ సూచన మాత్రమే, వైద్య సలహా కాదు.",
    ),
    Language.MR: (
        "स्वच्छ हवा योजना",
        "आजचे प्रमुख उपाय:",
        "परिणाम:",
        "फक्त सामान्य माहिती, वैद्यकीय सल्ला नाही.",
    ),
    Language.ML: (
        "ശുദ്ധവായു പദ്ധതി",
        "ഇന്നത്തെ പ്രധാന നടപടികൾ:",
        "ഫലം:",
        "പൊതുവായ വിവരം മാത്രം, വൈദ്യോപദേശമല്ല.",
    ),
}

_BAND_PALETTES: dict[AQIBand, dict[str, tuple[int, int, int]]] = {
    AQIBand.GOOD: {
        "bg": (241, 248, 244),
        "accent": (15, 81, 50),
        "accent_light": (209, 250, 229),
        "text": (15, 41, 30),
        "muted": (51, 82, 68),
        "border": (77, 131, 104),
        "tint": (228, 243, 234),
    },
    AQIBand.SATISFACTORY: {
        "bg": (238, 248, 247),
        "accent": (15, 94, 89),
        "accent_light": (204, 251, 241),
        "text": (13, 43, 41),
        "muted": (47, 84, 81),
        "border": (72, 131, 126),
        "tint": (223, 242, 240),
    },
    AQIBand.MODERATE: {
        "bg": (252, 248, 235),
        "accent": (133, 77, 14),
        "accent_light": (254, 243, 199),
        "text": (41, 28, 7),
        "muted": (92, 67, 25),
        "border": (147, 111, 34),
        "tint": (247, 237, 208),
    },
    AQIBand.POOR: {
        "bg": (253, 243, 237),
        "accent": (154, 52, 18),
        "accent_light": (255, 237, 213),
        "text": (46, 19, 7),
        "muted": (97, 53, 33),
        "border": (165, 91, 55),
        "tint": (251, 229, 214),
    },
    AQIBand.VERY_POOR: {
        "bg": (253, 241, 242),
        "accent": (153, 27, 27),
        "accent_light": (254, 226, 226),
        "text": (45, 12, 14),
        "muted": (99, 43, 46),
        "border": (165, 77, 83),
        "tint": (251, 226, 228),
    },
    AQIBand.SEVERE: {
        "bg": (246, 239, 247),
        "accent": (107, 29, 79),
        "accent_light": (243, 226, 240),
        "text": (38, 11, 29),
        "muted": (89, 45, 74),
        "border": (135, 80, 116),
        "tint": (236, 222, 239),
    },
}


@lru_cache(maxsize=8)
def read_ttf_cmap_codepoints(font_path: Path) -> frozenset[int]:
    """Parse TrueType cmap tables (format 4 and 12) to inspect supported Unicode codepoints."""
    data = font_path.read_bytes()
    num_tables = struct.unpack(">H", data[4:6])[0]
    tables: dict[bytes, bytes] = {}
    for idx in range(num_tables):
        start = 12 + idx * 16
        tag, _, offset, length = struct.unpack(">4sIII", data[start : start + 16])
        tables[tag] = data[offset : offset + length]

    cmap = tables.get(b"cmap")
    if not cmap:
        return frozenset()
    num_sub = struct.unpack(">H", cmap[2:4])[0]
    chars: set[int] = set()
    for idx in range(num_sub):
        rec_start = 4 + idx * 8
        _, _, off = struct.unpack(">HHI", cmap[rec_start : rec_start + 8])
        fmt = struct.unpack(">H", cmap[off : off + 2])[0]
        if fmt == 4:
            seg_count = struct.unpack(">H", cmap[off + 6 : off + 8])[0] // 2
            ends = struct.unpack(f">{seg_count}H", cmap[off + 14 : off + 14 + 2 * seg_count])
            starts = struct.unpack(
                f">{seg_count}H",
                cmap[off + 16 + 2 * seg_count : off + 16 + 4 * seg_count],
            )
            for s, e in zip(starts, ends, strict=True):
                if s != 0xFFFF:
                    chars.update(range(s, e + 1))
        elif fmt == 12:
            n_groups = struct.unpack(">I", cmap[off + 12 : off + 16])[0]
            for g in range(n_groups):
                g_off = off + 16 + g * 12
                s, e, _ = struct.unpack(">III", cmap[g_off : g_off + 12])
                chars.update(range(s, e + 1))
    return frozenset(chars)


def find_missing_glyphs(font_path: Path, text: str) -> list[str]:
    """Return any visible characters in text absent from font_path's cmap table."""
    supported = read_ttf_cmap_codepoints(font_path)
    missing: list[str] = []
    for ch in text:
        if ch.isspace():
            continue
        if ord(ch) not in supported and ch not in missing:
            missing.append(ch)
    return missing


def get_font_path(language: Language) -> Path:
    """Return the bundled OFL Noto Sans font file path for the given language."""
    filename = _FONT_FILE_BY_LANG.get(language, "NotoSans-Regular.ttf")
    candidate = FONTS_DIR / filename
    if candidate.is_file():
        return candidate
    return FONTS_DIR / "NotoSans-Regular.ttf"


def _load_font(font_path: Path, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load TrueType font using RAQM shaping when available, else BASIC layout."""
    if not font_path.is_file():
        return ImageFont.load_default()
    layout = ImageFont.Layout.RAQM if features.check("raqm") else ImageFont.Layout.BASIC
    return ImageFont.truetype(str(font_path), size=size, layout_engine=layout)


class CardService:
    """Generates original shareable Clean Air Plan PNG cards in all 6 languages."""

    def __init__(self, *, llm_client: LLMClient) -> None:
        """Initialize CardService with swappable LLMClient."""
        self.llm_client = llm_client

    @staticmethod
    def _draw_mixed_text(
        draw: ImageDraw.ImageDraw,
        xy: tuple[int, int],
        text: str,
        *,
        primary_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
        primary_cmap: frozenset[int],
        fallback_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
        fill: tuple[int, int, int],
    ) -> None:
        """Draw text using primary script font with per-segment Latin/symbol fallback."""
        if not primary_cmap:
            draw.text(xy, text, fill=fill, font=primary_font)
            return
        x, y = xy
        runs: list[tuple[bool, str]] = []
        for ch in text:
            use_primary = ch.isspace() or ord(ch) in primary_cmap
            if runs and runs[-1][0] == use_primary:
                runs[-1] = (use_primary, runs[-1][1] + ch)
            else:
                runs.append((use_primary, ch))
        for is_primary, segment in runs:
            font = primary_font if is_primary else fallback_font
            draw.text((x, y), segment, fill=fill, font=font)
            bbox = draw.textbbox((x, y), segment, font=font)
            x = int(bbox[2])

    @classmethod
    def _render_original_png(cls, req: PlanCardRequest) -> bytes:
        """Render a clean 960x540 original infographic card themed by CPCB AQI band."""
        band, label_en, _, _ = classify_aqi_band(req.aqi)
        palette = _BAND_PALETTES[band]
        lang = req.language
        primary_path = get_font_path(lang)
        latin_path = FONTS_DIR / "NotoSans-Regular.ttf"
        primary_cmap = (
            read_ttf_cmap_codepoints(primary_path) if primary_path.is_file() else frozenset()
        )

        f_title = _load_font(primary_path, 24)
        f_title_fb = _load_font(latin_path, 24)
        f_body = _load_font(primary_path, 17)
        f_body_fb = _load_font(latin_path, 17)
        f_sm = _load_font(primary_path, 14)
        f_sm_fb = _load_font(latin_path, 14)

        card_title, actions_hdr, impact_hdr, disclaimer_short = _CARD_STRINGS_BY_LANG[lang]
        tagline = APP_TAGLINES_BY_LANG.get(lang.value, APP_TAGLINE)

        width, height = 960, 540
        img = Image.new("RGB", (width, height), color=palette["bg"])
        draw = ImageDraw.Draw(img)

        # Band-themed header bar
        draw.rectangle([(0, 0), (width, 108)], fill=palette["accent"])

        # Original geometric leaf / fresh-air emblem on top-right
        draw.ellipse([(835, 18), (915, 98)], fill=palette["accent_light"])
        draw.polygon([(875, 28), (902, 58), (875, 88), (848, 58)], fill=palette["accent"])

        cls._draw_mixed_text(
            draw,
            (32, 22),
            f"BreatheRoute · {card_title}",
            primary_font=f_title,
            primary_cmap=primary_cmap,
            fallback_font=f_title_fb,
            fill=(255, 255, 255),
        )
        cls._draw_mixed_text(
            draw,
            (32, 60),
            f"{sanitize_user_text(req.location, 55)} | AQI {req.aqi} ({label_en})",
            primary_font=f_body,
            primary_cmap=primary_cmap,
            fallback_font=f_body_fb,
            fill=palette["accent_light"],
        )

        # Severity badge pill
        draw.rounded_rectangle([(32, 124), (320, 164)], radius=14, fill=palette["accent"])
        cls._draw_mixed_text(
            draw,
            (48, 134),
            f"AQI {req.aqi} · {label_en.upper()}",
            primary_font=f_body,
            primary_cmap=primary_cmap,
            fallback_font=f_body_fb,
            fill=(255, 255, 255),
        )

        # Headline wrapped cleanly
        headline_lines = textwrap.wrap(sanitize_user_text(req.headline, 150), width=68)[:2]
        y = 180
        for line in headline_lines:
            cls._draw_mixed_text(
                draw,
                (32, y),
                line,
                primary_font=f_body,
                primary_cmap=primary_cmap,
                fallback_font=f_body_fb,
                fill=palette["text"],
            )
            y += 28

        # Top actions card
        draw.rounded_rectangle(
            [(32, 246), (width - 32, 418)],
            radius=16,
            fill=(255, 255, 255),
            outline=palette["border"],
            width=2,
        )
        cls._draw_mixed_text(
            draw,
            (50, 260),
            actions_hdr,
            primary_font=f_body,
            primary_cmap=primary_cmap,
            fallback_font=f_body_fb,
            fill=palette["accent"],
        )
        action_y = 294
        for idx, action in enumerate(req.top_actions[:3], start=1):
            wrapped = textwrap.wrap(f"{idx}. {sanitize_user_text(action, 80)}", width=68)[:1]
            if wrapped:
                cls._draw_mixed_text(
                    draw,
                    (50, action_y),
                    wrapped[0],
                    primary_font=f_body,
                    primary_cmap=primary_cmap,
                    fallback_font=f_body_fb,
                    fill=palette["text"],
                )
                action_y += 34

        # Impact strip
        draw.rounded_rectangle([(32, 430), (width - 32, 474)], radius=10, fill=palette["tint"])
        cls._draw_mixed_text(
            draw,
            (48, 442),
            f"{impact_hdr} {sanitize_user_text(req.impact_summary, 78)}",
            primary_font=f_sm,
            primary_cmap=primary_cmap,
            fallback_font=f_sm_fb,
            fill=palette["accent"],
        )

        # Tagline footer
        cls._draw_mixed_text(
            draw,
            (32, 496),
            tagline,
            primary_font=f_sm,
            primary_cmap=primary_cmap,
            fallback_font=f_sm_fb,
            fill=palette["muted"],
        )
        cls._draw_mixed_text(
            draw,
            (540, 496),
            disclaimer_short,
            primary_font=f_sm,
            primary_cmap=primary_cmap,
            fallback_font=f_sm_fb,
            fill=palette["muted"],
        )

        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    async def generate_card(self, req: PlanCardRequest) -> PlanCardResponse:
        """Create a branded shareable PNG card carrying the localized BreatheRoute tagline."""
        band, _, _, _ = classify_aqi_band(req.aqi)
        prompt = (
            f"Minimalist original flat illustration infographic card using {band.value} AQI theme, "
            f"no logos or copyrighted characters, showing clean lungs and green leaves for "
            f"{sanitize_user_text(req.location, 40)} AQI {req.aqi}."
        )
        gen_bytes, mode = await self.llm_client.generate_card_image(prompt=prompt)
        if gen_bytes is not None:
            return PlanCardResponse(
                tagline=APP_TAGLINES_BY_LANG.get(req.language.value, APP_TAGLINE),
                mime_type="image/png",
                image_base64=base64.b64encode(gen_bytes).decode("ascii"),
                generation_mode=mode,
            )

        png_bytes = self._render_original_png(req)
        return PlanCardResponse(
            tagline=APP_TAGLINES_BY_LANG.get(req.language.value, APP_TAGLINE),
            mime_type="image/png",
            image_base64=base64.b64encode(png_bytes).decode("ascii"),
            generation_mode="pillow_card",
        )
