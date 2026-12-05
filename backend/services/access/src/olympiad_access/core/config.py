"""Настройки внутреннего gRPC-интерфейса."""

from pathlib import Path
from typing import Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AccessSettings(BaseSettings):
    """Файлы mTLS задаются вместе, чтобы исключить запуск без защиты."""

    model_config = SettingsConfigDict(env_ignore_empty=True)

    access_redis_url: SecretStr = SecretStr("redis://redis:6379/0")
    access_grpc_address: str | None = None
    access_registration_tokens: dict[str, SecretStr] = Field(default_factory=dict)
    access_grpc_cert: Path | None = None
    access_grpc_key: Path | None = None
    access_grpc_client_ca: Path | None = None

    @model_validator(mode="after")
    def require_complete_tls_config(self) -> Self:
        files = (self.access_grpc_cert, self.access_grpc_key, self.access_grpc_client_ca)
        if any(files) and (not all(files) or not self.access_grpc_address):
            raise ValueError("Для mTLS задай адрес, сертификат, ключ и CA клиентов gRPC.")
        return self
