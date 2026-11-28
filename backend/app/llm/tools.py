"""Typed tool schemas and allowlist-validated dispatcher for GenAI function calling."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.core.logging import get_logger, log_event
from app.core.security import sanitize_user_text
from app.models.profile import HouseholdProfile
from app.services.aqi import AQIService
from app.services.impact import ImpactCalculator
from app.services.rag import KnowledgeBaseIndex

logger = get_logger("llm.tools")


class GetLiveAqiArgs(BaseModel):
    """Arguments for get_live_aqi tool."""

    location: str = Field(..., min_length=1, max_length=100)


class GetForecastArgs(BaseModel):
    """Arguments for get_forecast tool."""

    location: str = Field(..., min_length=1, max_length=100)


class CalculateImpactArgs(BaseModel):
    """Arguments for calculate_impact tool."""

    action_id: str = Field(..., min_length=2, max_length=64)


class FindPurifierSizeArgs(BaseModel):
    """Arguments for find_purifier_size tool."""

    room_area: float = Field(..., ge=40.0, le=2000.0)


class GetKnowledgeArgs(BaseModel):
    """Arguments for get_knowledge tool."""

    topic: str = Field(..., min_length=2, max_length=200)


TOOL_DESCRIPTIONS: list[dict[str, Any]] = [
    {
        "name": "get_live_aqi",
        "description": "Fetch live/fallback AQI, band, PM2.5, and PM10 for a city, area, or PIN.",
        "parameters": {
            "type": "object",
            "properties": {"location": {"type": "string", "description": "City, area, or PIN"}},
            "required": ["location"],
        },
    },
    {
        "name": "get_forecast",
        "description": "Fetch 7-day air quality outlook and best daily ventilation windows.",
        "parameters": {
            "type": "object",
            "properties": {"location": {"type": "string", "description": "City, area, or PIN"}},
            "required": ["location"],
        },
    },
    {
        "name": "calculate_impact",
        "description": (
            "Calculate verified exposure reduction %, CO2 saved, and PM2.5 saved for an action_id."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action_id": {
                    "type": "string",
                    "description": "Allowlisted BreatheRoute action identifier.",
                }
            },
            "required": ["action_id"],
        },
    },
    {
        "name": "find_purifier_size",
        "description": "Calculate recommended HEPA purifier CADR (m3/hr) for a room area in sq ft.",
        "parameters": {
            "type": "object",
            "properties": {
                "room_area": {"type": "number", "description": "Room floor area in square feet"}
            },
            "required": ["room_area"],
        },
    },
    {
        "name": "get_knowledge",
        "description": "Retrieve curated CPCB, WHO, GRAP, mask, and indoor-air guidance chunks.",
        "parameters": {
            "type": "object",
            "properties": {"topic": {"type": "string", "description": "Air-quality topic query"}},
            "required": ["topic"],
        },
    },
]


class ToolDispatcher:
    """Validates tool names and arguments via Pydantic and allowlists before execution."""

    def __init__(
        self,
        *,
        aqi_service: AQIService,
        impact_calculator: ImpactCalculator,
        rag_index: KnowledgeBaseIndex,
    ) -> None:
        """Bind deterministic services used by assistant function calls."""
        self.aqi_service = aqi_service
        self.impact_calculator = impact_calculator
        self.rag_index = rag_index
        self._allowed_tools = {
            "get_live_aqi",
            "get_forecast",
            "calculate_impact",
            "find_purifier_size",
            "get_knowledge",
        }

    async def execute(
        self,
        tool_name: str,
        raw_args: dict[str, Any],
        *,
        profile: HouseholdProfile,
    ) -> dict[str, Any]:
        """Validate tool_name & arguments strictly, run the tool, and return JSON dict."""
        if tool_name not in self._allowed_tools:
            raise ValueError(f"Tool '{tool_name}' is not in the allowlist")

        log_event(logger, "tool_invoked", tool_name=tool_name)

        if tool_name == "get_live_aqi":
            parsed = GetLiveAqiArgs.model_validate(raw_args)
            loc = sanitize_user_text(parsed.location, max_length=100)
            aqi_data = await self.aqi_service.get_aqi(query=loc)
            return aqi_data.model_dump(mode="json")

        if tool_name == "get_forecast":
            parsed_fc = GetForecastArgs.model_validate(raw_args)
            loc = sanitize_user_text(parsed_fc.location, max_length=100)
            forecast = await self.aqi_service.get_forecast(location=loc)
            return forecast.model_dump(mode="json")

        if tool_name == "calculate_impact":
            parsed_imp = CalculateImpactArgs.model_validate(raw_args)
            if parsed_imp.action_id not in self.impact_calculator.valid_action_ids:
                raise ValueError(
                    f"action_id '{parsed_imp.action_id}' is not in emission_factors allowlist"
                )
            impact = self.impact_calculator.calculate_impact(parsed_imp.action_id, profile)
            return impact.model_dump(mode="json")

        if tool_name == "find_purifier_size":
            parsed_pur = FindPurifierSizeArgs.model_validate(raw_args)
            rec = self.impact_calculator.find_purifier_size(parsed_pur.room_area)
            return rec.model_dump(mode="json")

        if tool_name == "get_knowledge":
            parsed_kb = GetKnowledgeArgs.model_validate(raw_args)
            topic = sanitize_user_text(parsed_kb.topic, max_length=200)
            hits = self.rag_index.search(topic, top_k=3)
            return {"citations": [hit.model_dump(mode="json") for hit in hits]}

        return {}
