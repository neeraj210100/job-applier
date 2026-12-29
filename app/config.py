"""Runtime configuration for ApplyPilot."""

from __future__ import annotations

import logging
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

log = logging.getLogger("applypilot")


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE lines) so `cp .env.example .env` just works."""
    try:
        if not path.is_file():
            return
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


_load_dotenv(BASE_DIR / ".env")

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


_DATA_SUBDIRS = ("uploads", "tailored", "screenshots", "covers", "demo_uploads")


def _prepare_data_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    for sub in _DATA_SUBDIRS:
        (path / sub).mkdir(parents=True, exist_ok=True)
    if not os.access(path, os.W_OK):
        raise PermissionError(f"data directory is not writable: {path}")


def _candidate_data_dirs(requested: Path) -> list[Path]:
    """Where to look for a writable data dir, in order of preference."""
    candidates = [requested]
    posix = requested.as_posix()
    # A path like /app/data only exists inside the Docker image (WORKDIR /app).
    # On hosts that run the repo from another directory (e.g. Render's native
    # Python runtime), map it onto the project directory instead.
    if posix == "/app" or posix.startswith("/app/"):
        rel = posix[len("/app"):].lstrip("/")
        candidates.append(BASE_DIR / rel if rel else BASE_DIR)
    candidates.append(BASE_DIR / "data")
    candidates.append(Path(tempfile.gettempdir()) / "applypilot-data")

    unique: list[Path] = []
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate not in unique:
            unique.append(candidate)
    return unique


def _resolve_data_dir(requested: Path) -> tuple[Path, OSError | None]:
    first_exc: OSError | None = None
    for candidate in _candidate_data_dirs(requested):
        try:
            _prepare_data_dir(candidate)
        except OSError as exc:
            if first_exc is None:
                first_exc = exc
            continue
        return candidate, first_exc
    return requested, first_exc


@dataclass
class Settings:
    """All mutable state lives under ``data_dir``; nothing is written elsewhere."""

    data_dir: Path = field(default_factory=lambda: Path((os.getenv("APPLYPILOT_DATA_DIR") or "").strip() or str(BASE_DIR / "data")))
    host: str = field(default_factory=lambda: os.getenv("APPLYPILOT_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.getenv("APPLYPILOT_PORT", "8000")))
    public_base_url: str = field(default_factory=lambda: os.getenv("APPLYPILOT_PUBLIC_BASE_URL", "").strip())
    vault_key: str | None = field(default_factory=lambda: os.getenv("APPLYPILOT_VAULT_KEY") or None)
    anthropic_api_key: str | None = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY") or None)
    llm_model: str = field(default_factory=lambda: os.getenv("APPLYPILOT_LLM_MODEL", "claude-opus-5-6"))
    headless: bool = field(default_factory=lambda: _env_bool("APPLYPILOT_HEADLESS", True))
    browser_timeout_ms: int = 30000
    max_upload_bytes: int = 10 * 1024 * 1024

    def __post_init__(self) -> None:
        requested = Path(self.data_dir).expanduser().resolve()
        resolved, first_exc = _resolve_data_dir(requested)
        if first_exc is not None and resolved == requested:
            raise RuntimeError(
                f"Cannot create or write to the data directory {requested}: {first_exc}. "
                "Set APPLYPILOT_DATA_DIR to a writable location."
            ) from first_exc
        self.data_dir = resolved
        if first_exc is not None:
            log.warning(
                "Data directory %s is not writable (%s); using %s instead.",
                requested, first_exc, self.data_dir,
            )
        if not self.public_base_url:
            self.public_base_url = f"http://{self.host}:{self.port}"
        self.public_base_url = self.public_base_url.rstrip("/")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "applypilot.db"

    @property
    def vault_key_path(self) -> Path:
        return self.data_dir / ".vault.key"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def tailored_dir(self) -> Path:
        return self.data_dir / "tailored"

    @property
    def screenshots_dir(self) -> Path:
        return self.data_dir / "screenshots"

    @property
    def covers_dir(self) -> Path:
        return self.data_dir / "covers"

    @property
    def demo_uploads_dir(self) -> Path:
        return self.data_dir / "demo_uploads"

    @property
    def llm_configured(self) -> bool:
        """True when an Anthropic credential is likely available to the SDK."""
        if self.anthropic_api_key:
            return True
        if os.getenv("ANTHROPIC_AUTH_TOKEN"):
            return True
        # `ant auth login` writes profiles under ~/.config/anthropic
        config_dir = Path.home() / ".config" / "anthropic"
        return config_dir.exists() and any(config_dir.iterdir())
