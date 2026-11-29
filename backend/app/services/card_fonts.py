"""Bundled Noto font discovery, TrueType cmap inspection, and AQI band card palettes."""

from __future__ import annotations

import struct
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont, features

from app.core.config import FONTS_DIR
from app.models.aqi import AQIBand
from app.models.profile import Language

FONT_FILE_BY_LANG: dict[Language, str] = {
    Language.EN: "NotoSans-Regular.ttf",
    Language.HI: "NotoSansDevanagari-Regular.ttf",
    Language.MR: "NotoSansDevanagari-Regular.ttf",
    Language.TA: "NotoSansTamil-Regular.ttf",
    Language.TE: "NotoSansTelugu-Regular.ttf",
    Language.ML: "NotoSansMalayalam-Regular.ttf",
}

CARD_STRINGS_BY_LANG: dict[Language, tuple[str, str, str, str]] = {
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

BAND_PALETTES: dict[AQIBand, dict[str, tuple[int, int, int]]] = {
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


def _collect_format4_codepoints(cmap: bytes, off: int, chars: set[int]) -> None:
    """Collect BMP codepoints from a TrueType cmap format-4 subtable."""
    seg_count = struct.unpack(">H", cmap[off + 6 : off + 8])[0] // 2
    ends = struct.unpack(f">{seg_count}H", cmap[off + 14 : off + 14 + 2 * seg_count])
    starts = struct.unpack(
        f">{seg_count}H", cmap[off + 16 + 2 * seg_count : off + 16 + 4 * seg_count]
    )
    for start, end in zip(starts, ends, strict=True):
        if start != 0xFFFF:
            chars.update(range(start, end + 1))


def _collect_format12_codepoints(cmap: bytes, off: int, chars: set[int]) -> None:
    """Collect segmented Unicode codepoints from a TrueType cmap format-12 subtable."""
    n_groups = struct.unpack(">I", cmap[off + 12 : off + 16])[0]
    for group_idx in range(n_groups):
        g_off = off + 16 + group_idx * 12
        start, end, _ = struct.unpack(">III", cmap[g_off : g_off + 12])
        chars.update(range(start, end + 1))


@lru_cache(maxsize=8)
def read_ttf_cmap_codepoints(font_path: Path) -> frozenset[int]:
    """Parse TrueType cmap tables (format 4 and 12) to inspect supported codepoints."""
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
            _collect_format4_codepoints(cmap, off, chars)
        elif fmt == 12:
            _collect_format12_codepoints(cmap, off, chars)
    return frozenset(chars)


def find_missing_glyphs(font_path: Path, text: str) -> list[str]:
    """Return any visible characters in text absent from font_path's cmap table."""
    supported = read_ttf_cmap_codepoints(font_path)
    missing: list[str] = []
    for ch in text:
        if not ch.isspace() and ord(ch) not in supported and ch not in missing:
            missing.append(ch)
    return missing


def get_font_path(language: Language) -> Path:
    """Return the bundled OFL Noto Sans font file path for the given language."""
    filename = FONT_FILE_BY_LANG.get(language, "NotoSans-Regular.ttf")
    candidate = FONTS_DIR / filename
    return candidate if candidate.is_file() else FONTS_DIR / "NotoSans-Regular.ttf"


def load_font(font_path: Path, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load TrueType font using RAQM shaping when available, else BASIC layout."""
    if not font_path.is_file():
        return ImageFont.load_default()
    layout = ImageFont.Layout.RAQM if features.check("raqm") else ImageFont.Layout.BASIC
    return ImageFont.truetype(str(font_path), size=size, layout_engine=layout)
