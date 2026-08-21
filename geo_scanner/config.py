"""Configuration settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from typing import Optional
from pathlib import Path


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    concurrency: int = Field(default=10, description="Max concurrent browser instances")
    timeout: int = Field(default=30000, description="Page load timeout in milliseconds")
    rate_limit: float = Field(default=2.0, gt=0, description="Requests per second per domain")
    retry_count: int = Field(default=3, description="Max retries on failure")
    retry_delay: float = Field(default=1.0, description="Initial retry delay in seconds")

    headless: bool = Field(default=True, description="Run browsers in headless mode")
    screenshots: bool = Field(default=False, description="Capture screenshots")
    screenshot_dir: Path = Field(default=Path("output/screenshots"), description="Screenshot directory")
    manual_pause: bool = Field(default=False, description="Pause after page load for manual intervention (used by manual_rescue.py)")

    confidence_threshold: int = Field(default=30, ge=0, le=100, description="Minimum confidence to flag as having AV")
    wait_for_navigation: int = Field(default=5000, description="Wait time for JS to load (ms)")

    output_dir: Path = Field(default=Path("output"), description="Output directory")
    save_html: bool = Field(default=False, description="Save raw HTML for debugging")
    progress_file: Optional[Path] = Field(default=None, description="Progress file for resumability")

    log_level: str = Field(default="INFO", description="Logging level")
    verbose: bool = Field(default=False, description="Verbose output")

    model_config = SettingsConfigDict(
        env_prefix="AV_CHECKER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()


def get_settings() -> Settings:
    return settings


def update_settings(**kwargs) -> Settings:
    global settings
    current_values = settings.model_dump()
    current_values.update(kwargs)
    settings = Settings(**current_values)
    return settings
