from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", case_sensitive=False)
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.1"
    HTTP_TIMEOUT_S: int = 25
    MAX_FETCH_CHARS: int = 25000
    USER_AGENT: str = "local-llm-researcher/0.1 (+https://localhost)"
    MAX_PARALLEL_FETCH: int = 8

settings = Settings()
