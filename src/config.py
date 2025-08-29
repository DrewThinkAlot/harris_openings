from pydantic import BaseModel
import os


class Settings(BaseModel):
    firecrawl_api_key: str = os.getenv("FIRECRAWL_API_KEY", "")
    sheets_id: str | None = os.getenv("GOOGLE_SHEETS_ID") or None
    firecrawl_max_rpm: int = int(os.getenv("FIRECRAWL_MAX_RPM", "60"))
    cache_enabled: bool = (os.getenv("CACHE_ENABLED", "true").lower() == "true")
    
    # Ollama configuration
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "gpt-oss:120b")
    use_ollama: bool = (os.getenv("USE_OLLAMA", "true").lower() == "true")
    
    # CrewAI configuration
    crew_verbose: bool = (os.getenv("CREW_VERBOSE", "true").lower() == "true")
    crew_memory: bool = (os.getenv("CREW_MEMORY", "true").lower() == "true")


settings = Settings()
