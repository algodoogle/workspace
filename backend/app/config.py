from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Single-user auth. Used as Bearer token for REST + MCP, and to log the web UI in.
    workspace_token: str = ""

    data_dir: Path = Path("./data")
    database_url: str = ""  # defaults to sqlite:///<data_dir>/workspace.db
    timezone: str = "Europe/London"

    # Serve the built SvelteKit app from here, if it exists.
    frontend_dir: Path = Path("../frontend/build")
    cookie_secure: bool = False

    # When false (default), the MCP add_task tool stages tasks in the Triage Queue instead.
    mcp_direct_writes: bool = False

    # Read-only IMAP (Gmail: imap.gmail.com + an app password).
    imap_host: str = "imap.gmail.com"
    imap_port: int = 993
    imap_user: str = ""
    imap_password: str = ""
    imap_mailbox: str = "INBOX"
    scan_max_days: int = 14
    scan_max_messages: int = 200

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(self.data_dir / 'workspace.db').resolve().as_posix()}"

    @property
    def imap_configured(self) -> bool:
        return bool(self.imap_user and self.imap_password)


@lru_cache
def get_settings() -> Settings:
    return Settings()
