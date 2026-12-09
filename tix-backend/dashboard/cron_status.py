"""Read-only status for the schedules shipped with this application."""
import os
import subprocess
from datetime import datetime, timezone as dt_timezone
from functools import lru_cache
from time import monotonic
from zoneinfo import ZoneInfo

from django.utils import timezone

from cms.models import CMSWorkerRun


TIMERS = {
    "inventory": ("Fixture prices", "5 minutes after completion", "Resumes upcoming-event prices, up to 100 events / 3 minutes; defers during catalogue sync."),
    "bookings": ("Booking retries", "1 minute after completion", "Retries supplier bookings for paid orders."),
    "cart-reminders": ("Cart reminders", "5 minutes after completion", "Scans abandoned carts and sends eligible reminders."),
    "editorial": ("Editorial jobs", "1 minute after completion", "Processes queued editorial jobs in batches of 50."),
    "translation": ("Translations", "5 minutes after completion", "Processes queued translations in batches of 5."),
    "content-health": ("Content health", "5 minutes after completion", "Checks content and links in batches of 50."),
    "standings": ("La Liga standings", "Daily at 1 AM IST", "Refreshes the stored league standings."),
}


@lru_cache(maxsize=1)
def _units(time_bucket):
    names = [f"1boxoffice-{key}.{kind}" for key in TIMERS for kind in ("timer", "service")]
    fields = "Id,LoadState,ActiveState,Result,ExecMainStartTimestamp,ExecMainExitTimestamp,LastTriggerUSec"
    try:
        reply = subprocess.run(
            ["systemctl", "show", "--all", f"--property={fields}", *names],
            capture_output=True, text=True, timeout=1, env={**os.environ, "LC_ALL": "C", "TZ": "UTC"})
    except (OSError, subprocess.TimeoutExpired):
        return {}
    units = {}
    for block in reply.stdout.strip().split("\n\n"):
        item = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if item.get("Id"):
            units[item["Id"]] = item
    return units


def _stamp(unit, key):
    try:
        return datetime.strptime(unit[key], "%a %Y-%m-%d %H:%M:%S UTC").replace(tzinfo=dt_timezone.utc)
    except (KeyError, ValueError):
        return None


def _row(name, schedule, details, scheduler, outcome, start, end, running=False):
    def display(stamp):
        return stamp.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y %H:%M:%S") if stamp else "—"

    duration = "—"
    if start and (end or running):
        elapsed = (end or timezone.now()) - start
        if elapsed.total_seconds() >= 0:
            duration = str(elapsed).split(".")[0] + (" elapsed" if running else "")
    return dict(name=name, schedule=schedule, details=details, scheduler=scheduler, outcome=outcome,
                start=display(start), end=display(end), duration=duration)


def cron_rows(connection):
    units = _units(int(monotonic() // 30))
    workers = CMSWorkerRun.objects.in_bulk(TIMERS.keys())
    run = connection.runs.filter(trigger="scheduled").first() if connection.pk else None
    rows = [_row("Catalogue sync", "Daily at midnight IST", run.progress if run else "Synchronizes the supplier catalogue.",
                 "Configured" if connection.enabled and connection.automated else "Disabled",
                 run.status if run else "No recorded run", run.started_at if run else None,
                 run.finished_at if run else None, bool(run and run.status == "running"))]
    for key, (name, schedule, details) in TIMERS.items():
        timer = units.get(f"1boxoffice-{key}.timer", {})
        service = units.get(f"1boxoffice-{key}.service", {})
        scheduler = "Not installed" if timer.get("LoadState") == "not-found" else timer.get("ActiveState", "Host status unavailable")
        start = _stamp(service, "ExecMainStartTimestamp")
        end = _stamp(service, "ExecMainExitTimestamp")
        running = service.get("ActiveState") in ("activating", "active") and not end
        outcome = "Running" if running else service.get("Result") if end else None
        worker = workers.get(key)
        if worker and worker.started_at and (not start or worker.started_at >= start) and not end:
            start, end, outcome = worker.started_at, worker.finished_at, worker.state
            if end and end < start:
                end = None
            running = outcome == "running" and bool(worker.lease_until and worker.lease_until > timezone.now())
            if outcome == "running" and not running:
                outcome = "Completion unconfirmed"
        if worker and worker.state == "blocked" and worker.finished_at and start and worker.finished_at >= start:
            outcome = "Completed with issues"
        if worker and worker.finished_at and start and worker.finished_at >= start:
            counts = [f"{field.replace('_', ' ')} {value}" for field, value in (worker.result or {}).items()
                      if type(value) is int]
            if counts:
                details += " " + ", ".join(counts) + "."
        rows.append(_row(name, schedule, details, scheduler, outcome or "No recorded result", start, end, running))
    return rows
