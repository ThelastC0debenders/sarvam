from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    use_mock_sarvam: bool = True
    sarvam_api_key: str = ""
    frontend_origin: str = "http://localhost:5173"
    database_path: str = "galiguide.db"
    mock_latency_seconds: float = 0.4
    confidence_threshold: float = 0.8
    baseline_call_seconds: int = 480

    # Recordings whose speech is less than this many dB above the background count as noisy.
    min_snr_db: float = 8
    # "auto" follows the clock in India. Set "day" or "night" to demo either one.
    light_mode: Literal["auto", "day", "night"] = "auto"

    # Live calls to customers. Off until every value below is set.
    voice_agent_api_key: str = ""
    voice_agent_org_id: str = ""
    voice_agent_workspace_id: str = ""
    voice_agent_app_id: str = ""
    voice_agent_app_version: int = 0
    voice_agent_connection_id: str = ""
    voice_agent_phone_number: str = ""
    public_base_url: str = ""
    call_retry_seconds: float = 45
    call_timeout_seconds: float = 600

    @property
    def database_file(self) -> Path:
        # Relative paths resolve against backend/, whatever the working directory.
        return BASE_DIR / self.database_path


settings = Settings()
