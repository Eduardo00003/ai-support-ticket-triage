from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TRIAGE_", env_file=".env", extra="ignore")
    provider: Literal["demo", "bedrock"] = "demo"
    db_path: str = "data/tickets.db"
    model_id: str = ""
    aws_region: str = "us-east-1"
    api_key: str = ""
    max_attempts: int = Field(default=3, ge=1, le=3)
    retry_delay: float = Field(default=0.2, ge=0, le=2)
