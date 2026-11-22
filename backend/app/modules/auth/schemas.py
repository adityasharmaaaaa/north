from pydantic import EmailStr, Field, field_validator

from app.core.time import is_valid_timezone
from app.shared.schemas import Schema


class RegisterIn(Schema):
    email: EmailStr
    password: str = Field(min_length=10, max_length=256)
    display_name: str = Field(default="", max_length=120)
    timezone: str = "Asia/Kolkata"

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        if not is_valid_timezone(v):
            raise ValueError("Unknown IANA timezone")
        return v


class LoginIn(Schema):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
