from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ChainIQ Chat Backend"
    app_version: str = "1.0.0"
    assistant_name: str = "ChainIQ Assistant"
    assistant_service_scope: str = "procurement and supply chain services"

    openai_api_key: str = Field(default="")
    openai_model: str = Field(default="gpt-5.2")

    mongodb_uri: str = Field(default="mongodb://localhost:27017")
    mongodb_db_name: str = Field(default="chainiq_chat")

    mysql_host: str = Field(default="127.0.0.1")
    mysql_port: int = Field(default=3306)
    mysql_user: str = Field(default="root")
    mysql_password: str = Field(default="")
    mysql_database: str = Field(default="ChainIQ Chat")

    faq_csv_path: str = Field(default="DATA/faq_output.csv")
    max_query_rows: int = Field(default=500)

    @property
    def faq_csv_abs_path(self) -> Path:
        return Path(self.faq_csv_path).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
