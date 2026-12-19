from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import dotenv_values

from .llm import normalize_provider, provider_info, provider_requires_key

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    api_key: str = ""
    model: str = "deepseek-flash"
    base_url: str = "https://api.deepseek.com"
    provider: str = "deepseek"
    speech_api_key: str = ""
    speech_model: str = "speech-2.6-hd"
    speech_voice: str = "Chinese (Mandarin)_Gentleman"
    speech_speed: float = 1.0
    speech_base_url: str = "https://api.minimaxi.com/v1"
    speech_enabled: bool = False
    node_binary: str = "node"
    ffmpeg_binary: str = "ffmpeg"
    ffprobe_binary: str = "ffprobe"
    chromium_binary: str = ""

    @property
    def model_ready(self) -> bool:
        if not self.model.strip() or not self.base_url.strip():
            return False
        if not provider_requires_key(self.provider, self.base_url):
            return True
        return bool(self.api_key.strip())

    @property
    def speech_ready(self) -> bool:
        return self.speech_enabled and bool(self.speech_api_key.strip())


def get_settings(env_path: Path | None = None) -> Settings:
    # Read on demand so a local .env edit does not require restarting the service.
    local = dotenv_values(env_path or ROOT / ".env")
    def value(name: str, default: str = "") -> str:
        return (os.environ.get(name) or local.get(name) or default).strip()
    data_dir = Path(value("ZHIFRAME_DATA_DIR", ".zhiframe"))
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir
    provider = normalize_provider(value("LLM_PROVIDER", "deepseek"))
    preset = provider_info(provider)
    if provider == "deepseek":
        api_key = value("DEEPSEEK_API_KEY") or value("LLM_API_KEY")
        model = value("DEEPSEEK_MODEL") or value("LLM_MODEL", preset["default_model"])
        base_url = (value("DEEPSEEK_BASE_URL") or value("LLM_BASE_URL", preset["base_url"])).rstrip("/")
    else:
        api_key = value("LLM_API_KEY")
        model = value("LLM_MODEL", preset["default_model"])
        base_url = value("LLM_BASE_URL", preset["base_url"]).rstrip("/")
    return Settings(data_dir=data_dir, api_key=api_key,
                    model=model,
                    base_url=base_url,
                    provider=provider,
                    speech_api_key=value("MINIMAX_API_KEY"),
                    speech_model=value("MINIMAX_SPEECH_MODEL", "speech-2.6-hd"),
                    speech_voice=value("MINIMAX_VOICE_ID", "Chinese (Mandarin)_Gentleman"),
                    speech_speed=safe_speed(value("MINIMAX_SPEECH_SPEED", "1")),
                    speech_base_url=value("MINIMAX_BASE_URL", "https://api.minimaxi.com/v1").rstrip('/'),
                    speech_enabled=value("ZHIFRAME_SPEECH_ENABLED", "false").lower() == "true",
                    node_binary=value("ZHIFRAME_NODE", "node"),
                    ffmpeg_binary=value("ZHIFRAME_FFMPEG", "ffmpeg"),
                    ffprobe_binary=value("ZHIFRAME_FFPROBE", "ffprobe"),
                    chromium_binary=value("ZHIFRAME_CHROMIUM"))


def safe_speed(value: str) -> float:
    try:
        number = float(value)
        return number if .5 <= number <= 2 else 1.0
    except ValueError:
        return 1.0
