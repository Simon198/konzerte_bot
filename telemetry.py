"""Telemetry helpers for the monitoring stack.

The monitoring exporter reads the ``job_runs`` table to show how often each
scheduled job ran, whether it succeeded and how long it took. This module is the
write side: the job entry points wrap their work in :func:`record_job_run` so
every run is tracked without touching the application logic itself.
"""

import logging
import time
from contextlib import contextmanager
from datetime import datetime

from models.job_run import JobRun
from repository import session

logger = logging.getLogger(__name__)


@contextmanager
def record_job_run(job: str):  # pragma: no cover - DB I/O
    """Record a single job execution in the ``job_runs`` table.

    Usage::

        with record_job_run("scrape") as run:
            ok = web_scraping.load_and_persist_events()
            if not ok:
                run.status = "error"
                run.detail = "load_and_persist_events returned False"

    The row is committed once at the start (so a crash mid-run still leaves a
    record) and again at the end with the outcome. If the wrapped block raises,
    the exception is recorded and re-raised.
    """
    run = JobRun(job=job, started_at=datetime.now(), status="running")
    session.add(run)
    session.commit()

    started = time.monotonic()
    try:
        yield run
    except Exception as exc:  # pragma: no cover - defensive re-raise path
        run.status = "error"
        run.detail = f"{type(exc).__name__}: {exc}"
        raise
    else:
        if run.status == "running":
            run.status = "success"
    finally:
        run.finished_at = datetime.now()
        run.duration_seconds = time.monotonic() - started
        try:
            session.commit()
        except Exception:  # pragma: no cover - never mask the job's own error
            session.rollback()
            logger.exception("Could not record job run %r", job)
