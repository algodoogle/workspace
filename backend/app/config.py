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

    # Read-only Gmail over OAuth (preferred): a Google Cloud OAuth client ("Web application").
    # The app only ever asks for the gmail.readonly scope. See README "Email".
    gmail_client_id: str = ""
    gmail_client_secret: str = ""
    # Optional: the exact redirect URI registered in Google Cloud. Defaults to
    # <the address you opened the app at>/api/gmail/callback.
    gmail_redirect_uri: str = ""

    # Claude reviews every unread email during a scan and suggests a task for the email feed.
    # Needs an Anthropic API key; without one, the rule-based classifier is used instead.
    anthropic_api_key: str = ""
    claude_model: str = "claude-opus-5-5"
    claude_email_review: bool = True

    # Optional: a GitHub token for private repositories (read-only Contents + Issues is enough).
    # Public repositories work without one.
    github_token: str = ""

    # Container updates: set by the image build, and the optional updater (Watchtower) API.
    app_version: str = "dev"
    updater_url: str = ""
    updater_token: str = ""

    # Fallback: read-only IMAP (Gmail: imap.gmail.com + an app password).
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
