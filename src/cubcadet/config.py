from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CUBCADET_", env_file=".env", extra="ignore")

    # Database
    db_url: str = "mysql+pymysql://root:@localhost:3306/cubcadet"

    # Paths
    data_dir: Path = Path("data")
    manuals_dir: Path = Path("data/manuals")
    raw_dir: Path = Path("data/raw")

    # Scraping
    base_url: str = "https://www.cubcadet.ca"
    crawl_delay_seconds: float = 1.5
    max_retries: int = 3

    # RAG
    qdrant_path: str = "./qdrant_data"
    qdrant_url: str = ""  # when set, HTTP mode (used in Docker); overrides qdrant_path
    qdrant_collection: str = "cubcadet_manuals"
    accessories_collection: str = "cubcadet_accessories"
    embed_model: str = "BAAI/bge-base-en-v1.5"
    chunk_size: int = 512
    chunk_overlap: int = 64
    anthropic_api_key: str = ""
    api_base_url: str = "http://localhost:8000"

    # UI
    ui_host: str = "127.0.0.1"  # set to 0.0.0.0 in Docker

    # Logging
    log_level: str = "INFO"

    def model_post_init(self, __context: object) -> None:
        self.manuals_dir.mkdir(parents=True, exist_ok=True)
        self.raw_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
