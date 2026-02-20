from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "Voice Obfuscation API"
    MAX_FILE_SIZE_MB: int = 25
    SAMPLE_RATE: int = 16000

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()
