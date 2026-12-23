"""Pydantic v2 schemas for auth, profile, health, and consistent error envelope."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

BudgetCycleMode = Literal["calendar", "income_day"]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=80)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("display_name")
    @classmethod
    def _trim_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be blank.")
        return cleaned


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class DeleteAccountRequest(BaseModel):
    password: str = Field(default="", max_length=128)
    confirm_phrase: Literal["DELETE"] = "DELETE"


class UpdateProfileRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    monthly_income_paise: int | None = Field(default=None, ge=0)
    income_day: int | None = Field(default=None, ge=1, le=31)
    budget_cycle_mode: BudgetCycleMode | None = None
    monthly_savings_target_paise: int | None = Field(default=None, ge=0)
    monthly_total_budget_paise: int | None = Field(default=None, ge=0)

    @field_validator("display_name")
    @classmethod
    def _trim_optional_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be blank.")
        return cleaned


class CycleSummary(BaseModel):
    start: str
    end: str
    mode: BudgetCycleMode
    income_day: int
    total_days: int
    days_elapsed: int
    days_remaining_incl_today: int
    cycle_key: str
    label: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str
    is_demo: bool
    onboarding_completed: bool
    monthly_income_paise: int | None
    income_day: int
    budget_cycle_mode: BudgetCycleMode
    monthly_savings_target_paise: int
    monthly_total_budget_paise: int | None
    timezone: str
    created_at: datetime


class AuthSessionResponse(BaseModel):
    user: UserResponse
    csrf_token: str
    active_cycle: CycleSummary
    disclaimer: str = "This is a budgeting aid, not financial advice."


class SessionCheckResponse(BaseModel):
    authenticated: bool
    session: AuthSessionResponse | None = None
    disclaimer: str = "This is a budgeting aid, not financial advice."


class MessageResponse(BaseModel):
    message: str


class HealthResponse(BaseModel):
    status: Literal["ok"]
    database: Literal["ok"]
    app_env: str
    llm_enabled: bool
