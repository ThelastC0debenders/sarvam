from pathlib import Path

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

    @property
    def database_file(self) -> Path:
        # Relative paths resolve against backend/, whatever the working directory.
        return BASE_DIR / self.database_path


settings = Settings()
