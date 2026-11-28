"""Household profile and personalization schemas (browser-only PII design)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Language(StrEnum):
    """Supported UI and response languages (English, Hindi, Tamil, Telugu, Marathi, Malayalam)."""

    EN = "en"
    HI = "hi"
    TA = "ta"
    TE = "te"
    MR = "mr"
    ML = "ml"


class HouseholdMember(StrEnum):
    """Vulnerable or priority household groups."""

    KIDS = "kids"
    ELDERLY = "elderly"
    ASTHMA_SENSITIVE = "asthma_sensitive"
    PETS = "pets"


class CommuteMode(StrEnum):
    """Primary daily travel mode."""

    WALK_CYCLE = "walk_cycle"
    TWO_WHEELER = "two_wheeler"
    CAR = "car"
    METRO_BUS = "metro_bus"
    WORK_FROM_HOME = "work_from_home"


class HomeType(StrEnum):
    """Dwelling structure affecting infiltration and ventilation."""

    APARTMENT = "apartment"
    INDEPENDENT_HOUSE = "independent_house"


class CookingFuel(StrEnum):
    """Primary household cooking fuel."""

    LPG = "lpg"
    INDUCTION = "induction"
    BIOMASS = "biomass"


class BudgetLevel(StrEnum):
    """Household budget tier for action prioritization."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class HouseholdProfile(BaseModel):
    """Anonymous household configuration passed statelessly from browser localStorage."""

    # Ignore deprecated fields (e.g., legacy 'detail_level' or 'tone') from old clients safely.
    model_config = ConfigDict(extra="ignore")

    members: list[HouseholdMember] = Field(default_factory=list, max_length=4)
    commute_mode: CommuteMode = CommuteMode.METRO_BUS
    home_type: HomeType = HomeType.APARTMENT
    cooking_fuel: CookingFuel = CookingFuel.LPG
    budget: BudgetLevel = BudgetLevel.MEDIUM
    room_area_sqft: float = Field(default=180.0, ge=40.0, le=2000.0)
    language: Language = Language.EN

    @field_validator("members")
    @classmethod
    def deduplicate_members(cls, value: list[HouseholdMember]) -> list[HouseholdMember]:
        """Deduplicate household member flags while preserving order."""
        return list(dict.fromkeys(value))

    @property
    def has_vulnerable_members(self) -> bool:
        """Return True if household includes kids, elderly, or asthma-sensitive people."""
        vulnerable = {
            HouseholdMember.KIDS,
            HouseholdMember.ELDERLY,
            HouseholdMember.ASTHMA_SENSITIVE,
        }
        return any(member in vulnerable for member in self.members)

    def cache_fingerprint(self) -> dict[str, Any]:
        """Return deterministic dictionary for response cache keying."""
        return {
            "members": sorted(m.value for m in self.members),
            "commute_mode": self.commute_mode.value,
            "home_type": self.home_type.value,
            "cooking_fuel": self.cooking_fuel.value,
            "budget": self.budget.value,
            "room_bucket": int(round(self.room_area_sqft / 50.0) * 50),
            "language": self.language.value,
        }
