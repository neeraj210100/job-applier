"""Form automation package (Playwright browser + pure field mapping)."""

from .browser import AutomationError, prepare_application, resolve_url, submit_application

__all__ = ["AutomationError", "prepare_application", "resolve_url", "submit_application"]
