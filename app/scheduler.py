"""Periodic job fetching via APScheduler (in-process, single worker)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

log = logging.getLogger("applypilot.scheduler")

JOB_ID = "periodic-fetch"


class FetchScheduler:
    def __init__(self, services) -> None:  # noqa: ANN001
        self.services = services
        self._scheduler = BackgroundScheduler(timezone=timezone.utc, daemon=True)
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self._scheduler.start()
        self._started = True
        self.reschedule()

    def shutdown(self) -> None:
        if self._started:
            try:
                self._scheduler.shutdown(wait=False)
            except Exception:  # noqa: BLE001
                pass
            self._started = False

    def reschedule(self) -> None:
        """(Re)apply the interval from runtime settings."""
        if not self._started:
            return
        try:
            self._scheduler.remove_job(JOB_ID)
        except Exception:  # noqa: BLE001 - job may not exist yet
            pass
        settings = self.services.get_runtime_settings()
        if not settings.get("schedule_enabled"):
            return
        minutes = int(settings.get("interval_minutes") or 180)
        self._scheduler.add_job(
            self.services.run_fetch_cycle,
            trigger=IntervalTrigger(minutes=minutes, timezone=timezone.utc),
            id=JOB_ID,
            name="Periodic job fetch",
            kwargs={"trigger": "schedule"},
            max_instances=1,
            coalesce=True,
            misfire_grace_time=300,
            replace_existing=True,
        )

    def next_run(self) -> str | None:
        if not self._started:
            return None
        job = self._scheduler.get_job(JOB_ID)
        if not job or not getattr(job, "next_run_time", None):
            return None
        nxt: datetime = job.next_run_time
        return nxt.astimezone(timezone.utc).isoformat(timespec="seconds")
