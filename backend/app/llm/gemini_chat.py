"""Gemini function-calling loop helper with optional context cache and Search fallback."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from typing import TYPE_CHECKING, Any

from google import genai
from google.genai import types

from app.core.config import Settings
from app.core.logging import get_logger, log_event
from app.llm.gemini_helpers import (
    COOLDOWN_SECONDS_CLIENT_ERR,
    attempt_timeout,
    default_safety_settings,
    extract_usage,
    gemini_tool_declarations,
    is_client_error,
    thinking_config,
)
from app.llm.schemas import (
    LLM_PROVIDER_ERRORS,
    LLMUsage,
    extract_grounding_citations,
    sanitize_error_details,
)
from app.models.chat import CitationItem
from app.models.profile import HouseholdProfile

if TYPE_CHECKING:
    from app.llm.tools import ToolDispatcher

logger = get_logger("llm.gemini_chat")

_MAX_TOOL_TURNS = 4


async def _call_chat_model(
    client: genai.Client,
    *,
    settings: Settings,
    concise_system_prompt: str,
    model_name: str,
    contents: list[Any],
    max_tokens: int,
    attempt_idx: int,
    cache_name: str | None,
    use_search: bool,
    on_disable_grounding: Callable[[float], None],
) -> Any:
    """Execute one chat turn, degrading cache/search on 4xx quota/permission errors."""
    config = types.GenerateContentConfig(
        system_instruction=None if cache_name else concise_system_prompt,
        cached_content=cache_name,
        max_output_tokens=max_tokens,
        temperature=0.3,
        thinking_config=thinking_config(model_name),
        safety_settings=default_safety_settings(),
        tools=gemini_tool_declarations(include_search=use_search),
    )
    try:
        return await asyncio.wait_for(
            client.aio.models.generate_content(model=model_name, contents=contents, config=config),
            timeout=attempt_timeout(settings, attempt_idx),
        )
    except LLM_PROVIDER_ERRORS as exc:
        if not (is_client_error(exc) and (cache_name is not None or use_search)):
            raise
        if use_search:
            on_disable_grounding(time.monotonic() + COOLDOWN_SECONDS_CLIENT_ERR)
        log_event(
            logger,
            "chat_optional_feature_disabled",
            model=model_name,
            **sanitize_error_details(exc),
        )
        fallback_cfg = types.GenerateContentConfig(
            system_instruction=concise_system_prompt,
            max_output_tokens=max_tokens,
            temperature=0.3,
            thinking_config=thinking_config(model_name),
            safety_settings=default_safety_settings(),
            tools=gemini_tool_declarations(include_search=False),
        )
        return await asyncio.wait_for(
            client.aio.models.generate_content(
                model=model_name, contents=contents, config=fallback_cfg
            ),
            timeout=attempt_timeout(settings, attempt_idx),
        )


async def _execute_function_calls(
    fn_calls: list[Any],
    *,
    tools: ToolDispatcher,
    profile: HouseholdProfile,
) -> types.Content:
    """Run Gemini-requested allowlisted tools and build tool response parts."""
    fn_parts: list[types.Part] = []
    for call in fn_calls:
        name = str(getattr(call, "name", ""))
        args = dict(getattr(call, "args", {}) or {})
        try:
            result = await tools.execute(name, args, profile=profile)
        except LLM_PROVIDER_ERRORS as exc:
            log_event(logger, "chat_tool_execution_error", tool=name, error=type(exc).__name__)
            result = {"error": str(exc)}
        fn_parts.append(types.Part.from_function_response(name=name, response=result))
    return types.Content(role="tool", parts=fn_parts)


async def run_model_tool_loop(
    client: genai.Client,
    *,
    settings: Settings,
    concise_system_prompt: str,
    model_name: str,
    attempt_idx: int,
    user_prompt: str,
    profile: HouseholdProfile,
    tools: ToolDispatcher,
    max_tokens: int,
    cache_name: str | None,
    use_search: bool,
    on_disable_grounding: Callable[[float], None],
) -> tuple[str, list[CitationItem], LLMUsage]:
    """Run up to _MAX_TOOL_TURNS function-calling iterations for one candidate model."""
    contents: list[Any] = [user_prompt]
    totals = [0, 0, 0]
    search_citations: list[CitationItem] = []

    for _ in range(_MAX_TOOL_TURNS):
        response = await _call_chat_model(
            client,
            settings=settings,
            concise_system_prompt=concise_system_prompt,
            model_name=model_name,
            contents=contents,
            max_tokens=max_tokens,
            attempt_idx=attempt_idx,
            cache_name=cache_name,
            use_search=use_search,
            on_disable_grounding=on_disable_grounding,
        )
        usage = extract_usage(response)
        totals[0] += usage.prompt_tokens
        totals[1] += usage.output_tokens
        totals[2] += usage.cached_tokens
        search_citations.extend(extract_grounding_citations(response))

        fn_calls = getattr(response, "function_calls", None)
        if not fn_calls:
            return (
                response.text or "",
                search_citations,
                LLMUsage(totals[0], totals[1], totals[2], "gemini"),
            )
        if response.candidates and response.candidates[0].content:
            contents.append(response.candidates[0].content)
        contents.append(await _execute_function_calls(fn_calls, tools=tools, profile=profile))

    return (
        "Please review your Clean Air Plan metrics above.",
        search_citations,
        LLMUsage(totals[0], totals[1], totals[2], "gemini"),
    )


async def _stream_single_attempt(
    client: genai.Client,
    *,
    settings: Settings,
    concise_system_prompt: str,
    model_name: str,
    cur_cache: str | None,
    cur_grounding: bool,
    attempt_idx: int,
    prompt: str,
) -> AsyncIterator[str]:
    """Open a single Gemini SSE text stream and yield non-empty text deltas."""
    gemini_tools: list[types.ToolUnion] | None = (
        [types.Tool(google_search=types.GoogleSearch())] if cur_grounding else None
    )
    config = types.GenerateContentConfig(
        system_instruction=None if cur_cache else concise_system_prompt,
        cached_content=cur_cache,
        max_output_tokens=settings.max_chat_tokens,
        temperature=0.3,
        thinking_config=thinking_config(model_name),
        safety_settings=default_safety_settings(),
        tools=gemini_tools,
    )
    stream = await asyncio.wait_for(
        client.aio.models.generate_content_stream(model=model_name, contents=prompt, config=config),
        timeout=attempt_timeout(settings, attempt_idx),
    )
    async for chunk in stream:
        if getattr(chunk, "text", None):
            yield str(chunk.text)


async def stream_chat_with_gemini(
    client: genai.Client,
    *,
    settings: Settings,
    concise_system_prompt: str,
    attempts: list[tuple[str, str | None, bool]],
    prompt: str,
    on_disable_grounding: Callable[[float], None],
) -> AsyncIterator[str]:
    """Try ordered Gemini stream attempts with graceful grounding/cache downgrade."""
    last_err: Exception | None = None
    for idx, (model_name, cur_cache, cur_grounding) in enumerate(attempts):
        emitted = False
        try:
            async for chunk_text in _stream_single_attempt(
                client,
                settings=settings,
                concise_system_prompt=concise_system_prompt,
                model_name=model_name,
                cur_cache=cur_cache,
                cur_grounding=cur_grounding,
                attempt_idx=idx,
                prompt=prompt,
            ):
                emitted = True
                yield chunk_text
            if emitted:
                return
        except LLM_PROVIDER_ERRORS as exc:
            last_err = exc
            if cur_grounding and is_client_error(exc):
                on_disable_grounding(time.monotonic() + COOLDOWN_SECONDS_CLIENT_ERR)
            log_event(
                logger,
                "chat_stream_retry",
                model=model_name,
                grounding=cur_grounding,
                **sanitize_error_details(exc),
            )
            if emitted:
                return
    raise last_err or RuntimeError("All Gemini chat stream attempts failed")
