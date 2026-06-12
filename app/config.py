"""Application configuration constants."""


class Config:
    PORT: int = 8000
    DB_PATH: str = "aba.db"
    DOWNLOAD_DIR: str = "downloads"
    MAX_QUERY_CONCURRENCY: int = 4
    MAX_DOWNLOAD_CONCURRENCY: int = 4
    SSH_TIMEOUT: int = 15
    SSH_COMMAND_TIMEOUT: int = 30


config = Config()