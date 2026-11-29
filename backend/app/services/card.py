"""Branded shareable Clean Air Plan card image generator with Noto fonts and shaping."""

from __future__ import annotations

import base64
import io
import textwrap
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from app.core.config import APP_TAGLINE, APP_TAGLINES_BY_LANG, FONTS_DIR
from app.core.security import sanitize_user_text
from app.llm.client import LLMClient
from app.models.plan import PlanCardRequest, PlanCardResponse
from app.services.aqi import classify_aqi_band
from app.services.card_fonts import (
    BAND_PALETTES,
    CARD_STRINGS_BY_LANG,
    find_missing_glyphs,
    get_font_path,
    load_font,
    read_ttf_cmap_codepoints,
)

CARD_WIDTH = 960
CARD_HEIGHT = 540
WHITE_RGB = (255, 255, 255)


@dataclass(frozen=True)
class _CardFonts:
    """Primary and Latin fallback font trio paired with primary cmap codepoints."""

    primary_cmap: frozenset[int]
    title: ImageFont.FreeTypeFont | ImageFont.ImageFont
    title_fb: ImageFont.FreeTypeFont | ImageFont.ImageFont
    body: ImageFont.FreeTypeFont | ImageFont.ImageFont
    body_fb: ImageFont.FreeTypeFont | ImageFont.ImageFont
    small: ImageFont.FreeTypeFont | ImageFont.ImageFont
    small_fb: ImageFont.FreeTypeFont | ImageFont.ImageFont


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
    def _draw_header(
        cls,
        draw: ImageDraw.ImageDraw,
        *,
        req: PlanCardRequest,
        label_en: str,
        card_title: str,
        palette: dict[str, tuple[int, int, int]],
        fonts: _CardFonts,
    ) -> None:
        """Render the themed card header bar, geometric emblem, and AQI pill."""
        draw.rectangle([(0, 0), (CARD_WIDTH, 108)], fill=palette["accent"])
        draw.ellipse([(835, 18), (915, 98)], fill=palette["accent_light"])
        draw.polygon([(875, 28), (902, 58), (875, 88), (848, 58)], fill=palette["accent"])

        cls._draw_mixed_text(
            draw,
            (32, 22),
            f"BreatheRoute · {card_title}",
            primary_font=fonts.title,
            primary_cmap=fonts.primary_cmap,
            fallback_font=fonts.title_fb,
            fill=WHITE_RGB,
        )
        cls._draw_mixed_text(
            draw,
            (32, 60),
            f"{sanitize_user_text(req.location, 55)} | AQI {req.aqi} ({label_en})",
            primary_font=fonts.body,
            primary_cmap=fonts.primary_cmap,
            fallback_font=fonts.body_fb,
            fill=palette["accent_light"],
        )
        draw.rounded_rectangle([(32, 124), (320, 164)], radius=14, fill=palette["accent"])
        cls._draw_mixed_text(
            draw,
            (48, 134),
            f"AQI {req.aqi} · {label_en.upper()}",
            primary_font=fonts.body,
            primary_cmap=fonts.primary_cmap,
            fallback_font=fonts.body_fb,
            fill=WHITE_RGB,
        )

    @classmethod
    def _draw_body(
        cls,
        draw: ImageDraw.ImageDraw,
        *,
        req: PlanCardRequest,
        actions_hdr: str,
        palette: dict[str, tuple[int, int, int]],
        fonts: _CardFonts,
    ) -> None:
        """Render wrapped headline and top-3 priority actions card."""
        y = 180
        for line in textwrap.wrap(sanitize_user_text(req.headline, 150), width=68)[:2]:
            cls._draw_mixed_text(
                draw,
                (32, y),
                line,
                primary_font=fonts.body,
                primary_cmap=fonts.primary_cmap,
                fallback_font=fonts.body_fb,
                fill=palette["text"],
            )
            y += 28

        draw.rounded_rectangle(
            [(32, 246), (CARD_WIDTH - 32, 418)],
            radius=16,
            fill=WHITE_RGB,
            outline=palette["border"],
            width=2,
        )
        cls._draw_mixed_text(
            draw,
            (50, 260),
            actions_hdr,
            primary_font=fonts.body,
            primary_cmap=fonts.primary_cmap,
            fallback_font=fonts.body_fb,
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
                    primary_font=fonts.body,
                    primary_cmap=fonts.primary_cmap,
                    fallback_font=fonts.body_fb,
                    fill=palette["text"],
                )
                action_y += 34

    @classmethod
    def _draw_footer(
        cls,
        draw: ImageDraw.ImageDraw,
        *,
        req: PlanCardRequest,
        impact_hdr: str,
        tagline: str,
        disclaimer_short: str,
        palette: dict[str, tuple[int, int, int]],
        fonts: _CardFonts,
    ) -> None:
        """Render the impact highlight strip and localized disclaimer footer."""
        draw.rounded_rectangle([(32, 430), (CARD_WIDTH - 32, 474)], radius=10, fill=palette["tint"])
        cls._draw_mixed_text(
            draw,
            (48, 442),
            f"{impact_hdr} {sanitize_user_text(req.impact_summary, 78)}",
            primary_font=fonts.small,
            primary_cmap=fonts.primary_cmap,
            fallback_font=fonts.small_fb,
            fill=palette["accent"],
        )
        cls._draw_mixed_text(
            draw,
            (32, 496),
            tagline,
            primary_font=fonts.small,
            primary_cmap=fonts.primary_cmap,
            fallback_font=fonts.small_fb,
            fill=palette["muted"],
        )
        cls._draw_mixed_text(
            draw,
            (540, 496),
            disclaimer_short,
            primary_font=fonts.small,
            primary_cmap=fonts.primary_cmap,
            fallback_font=fonts.small_fb,
            fill=palette["muted"],
        )

    @classmethod
    def _render_original_png(cls, req: PlanCardRequest) -> bytes:
        """Render a clean 960x540 original infographic card themed by CPCB AQI band."""
        band, label_en, _, _ = classify_aqi_band(req.aqi)
        palette = BAND_PALETTES[band]
        primary_path = get_font_path(req.language)
        latin_path = FONTS_DIR / "NotoSans-Regular.ttf"
        fonts = _CardFonts(
            primary_cmap=(
                read_ttf_cmap_codepoints(primary_path) if primary_path.is_file() else frozenset()
            ),
            title=load_font(primary_path, 24),
            title_fb=load_font(latin_path, 24),
            body=load_font(primary_path, 17),
            body_fb=load_font(latin_path, 17),
            small=load_font(primary_path, 14),
            small_fb=load_font(latin_path, 14),
        )
        card_title, actions_hdr, impact_hdr, disclaimer_short = CARD_STRINGS_BY_LANG[req.language]
        tagline = APP_TAGLINES_BY_LANG.get(req.language.value, APP_TAGLINE)

        img = Image.new("RGB", (CARD_WIDTH, CARD_HEIGHT), color=palette["bg"])
        draw = ImageDraw.Draw(img)
        cls._draw_header(
            draw, req=req, label_en=label_en, card_title=card_title, palette=palette, fonts=fonts
        )
        cls._draw_body(draw, req=req, actions_hdr=actions_hdr, palette=palette, fonts=fonts)
        cls._draw_footer(
            draw,
            req=req,
            impact_hdr=impact_hdr,
            tagline=tagline,
            disclaimer_short=disclaimer_short,
            palette=palette,
            fonts=fonts,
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


__all__ = [
    "CardService",
    "find_missing_glyphs",
    "get_font_path",
    "read_ttf_cmap_codepoints",
]
