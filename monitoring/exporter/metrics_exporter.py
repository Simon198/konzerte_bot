#!/usr/bin/env python3
"""konzerte_bot — Prometheus metrics exporter.

Serves bot metrics (users, events per source, interests, job runs, DB size)
from the application database in the Prometheus text-exposition format. It is
read-only: the SQLite connection is opened with ``PRAGMA query_only=ON``.

The process/unit side of the picture (is the bot service active? how many
restarts? timer status?) is provided by node_exporter's systemd collector, not
by this exporter. This exporter only reads application data.

Run it with the venv interpreter from the repository root::

    .venv/bin/python -m monitoring.exporter.metrics_exporter

or install it as the ``konzerte_bot_exporter.service`` systemd unit
(see ``monitoring/install.sh``).
"""

from __future__ import annotations

import logging
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from models.band import Band
from models.event import Event, Source
from models.genre import Genre
from models.job_run import JobRun
from models.user import Interest, Observed, User

logger = logging.getLogger("konzerte_bot_exporter")
logging.basicConfig(level=logging.INFO)

DATABASE_URL = os.getenv("KONZERTE_BOT_DATABASE_URL", "sqlite:///concerts.db")
ADDR = os.getenv("KONZERTE_BOT_EXPORTER_ADDR", "127.0.0.1")
PORT = int(os.getenv("KONZERTE_BOT_EXPORTER_PORT", "9101"))

engine = create_engine(DATABASE_URL)

if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def _query_only(dbapi_connection, _connection_record):  # pragma: no cover
        # Defense in depth: the exporter only ever issues SELECTs.
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA query_only=ON")
        cursor.close()


Session = sessionmaker(bind=engine, expire_on_commit=False)


class Sample:
    """A single metric sample in the Prometheus text-exposition format."""

    def __init__(self, name, help_text, value, labels=None, kind="gauge"):
        self.name = name
        self.help_text = help_text
        self.value = value
        self.labels = labels or {}
        self.kind = kind

    def label_str(self) -> str:
        if not self.labels:
            return ""
        parts = [f'{key}="{_escape(value)}"' for key, value in self.labels.items()]
        return "{" + ",".join(parts) + "}"


def _escape(value) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
    )


def _format_value(value) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    return repr(float(value))


def render(samples: list[Sample]) -> str:
    """Render samples into the Prometheus text-exposition format (pure)."""
    lines: list[str] = []
    emitted: set[str] = set()
    for sample in samples:
        if sample.name not in emitted:
            lines.append(f"# HELP {sample.name} {sample.help_text}")
            lines.append(f"# TYPE {sample.name} {sample.kind}")
            emitted.add(sample.name)
        lines.append(f"{sample.name}{sample.label_str()} {_format_value(sample.value)}")
    return "\n".join(lines) + "\n"


def collect(session) -> list[Sample]:  # pragma: no cover - DB I/O
    """Gather bot metrics from the database into ``Sample`` objects."""
    samples: list[Sample] = []

    def count(model, where=None) -> int:
        stmt = select(func.count()).select_from(model)
        if where is not None:
            stmt = stmt.where(where)
        return session.scalar(stmt) or 0

    samples.append(Sample("konzerte_bot_up", "Whether the exporter read the DB.", 1))
    samples.append(Sample("konzerte_bot_users", "Registered users.", count(User)))
    samples.append(
        Sample(
            "konzerte_bot_users_consented",
            "Users who gave consent.",
            count(User, User.consent_given.is_(True)),
        )
    )
    samples.append(
        Sample(
            "konzerte_bot_users_admins",
            "Admin users.",
            count(User, User.is_admin.is_(True)),
        )
    )
    samples.append(Sample("konzerte_bot_events", "Stored events.", count(Event)))
    for source in Source:
        samples.append(
            Sample(
                "konzerte_bot_events_by_source",
                "Stored events per source.",
                count(Event, Event.source == source),
                labels={"source": source.value},
            )
        )
    samples.append(
        Sample(
            "konzerte_bot_events_upcoming",
            "Events on or after today.",
            count(Event, Event.event_date >= func.current_date()),
        )
    )
    samples.append(Sample("konzerte_bot_bands", "Stored bands.", count(Band)))
    samples.append(Sample("konzerte_bot_genres", "Stored genres.", count(Genre)))
    samples.append(
        Sample("konzerte_bot_interests", "Interest rows.", count(Interest))
    )
    samples.append(
        Sample("konzerte_bot_observed", "Observed-event rows.", count(Observed))
    )

    # Database file size (informational, helps spot unbounded growth).
    db_size = 0
    try:
        db_path = engine.url.database
        if db_path and os.path.isfile(db_path):
            db_size = os.path.getsize(db_path)
    except (OSError, TypeError):  # pragma: no cover - non-file URLs
        db_size = 0
    samples.append(
        Sample(
            "konzerte_bot_db_size_bytes",
            "Database file size in bytes.",
            db_size,
        )
    )

    # Job runs: success/failure counter + last run timestamp/duration. Guarded
    # so the exporter still serves the rest of the metrics if the job_runs table
    # has not been created yet (i.e. monitoring installed before the app's
    # ``alembic upgrade head`` has run).
    try:
        rows = session.execute(
            select(JobRun.job, JobRun.status, func.count())
            .group_by(JobRun.job, JobRun.status)
        ).all()
        for job, status, total in rows:
            samples.append(
                Sample(
                    "konzerte_bot_job_runs_total",
                    "Job runs grouped by outcome.",
                    total,
                    labels={"job_name": job, "status": status},
                    kind="counter",
                )
            )

        for job in session.scalars(select(JobRun.job).distinct()).all():
            last = session.scalar(
                select(JobRun)
                .where(JobRun.job == job)
                .order_by(JobRun.started_at.desc())
                .limit(1)
            )
            if last is None:  # pragma: no cover - distinct() implies >= 1 row
                continue
            samples.append(
                Sample(
                    "konzerte_bot_job_last_run_timestamp_seconds",
                    "Start time of the most recent job run (Unix seconds).",
                    last.started_at.timestamp(),
                    labels={"job_name": job},
                )
            )
            samples.append(
                Sample(
                    "konzerte_bot_job_last_duration_seconds",
                    "Duration of the most recent job run in seconds.",
                    last.duration_seconds or 0,
                    labels={"job_name": job},
                )
            )
            samples.append(
                Sample(
                    "konzerte_bot_job_last_success",
                    "Whether the most recent job run succeeded (1) or failed (0).",
                    last.status == "success",
                    labels={"job_name": job},
                )
            )
    except Exception:  # pragma: no cover - missing table / driver-specific error
        logger.warning("Could not read job_runs table; job metrics skipped")

    return samples


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # pragma: no cover - HTTP server plumbing
        if self.path == "/metrics":
            self._serve_metrics()
        elif self.path == "/healthz":
            self._text(200, "ok\n")
        elif self.path == "/":
            self._text(200, "konzerte_bot metrics exporter — see /metrics\n")
        else:
            self._text(404, "not found\n")

    def _serve_metrics(self):  # pragma: no cover - HTTP server plumbing
        started = time.monotonic()
        session = Session()
        try:
            samples = collect(session)
            samples.append(
                Sample(
                    "konzerte_bot_exporter_scrape_duration_seconds",
                    "Time spent collecting the metrics for this scrape.",
                    time.monotonic() - started,
                )
            )
            self._text(
                200,
                render(samples),
                content_type="text/plain; version=0.0.4; charset=utf-8",
            )
        except Exception:  # pragma: no cover - defensive
            logger.exception("Error while collecting metrics")
            self._text(500, "error\n")
        finally:
            session.close()

    def _text(self, code, body, content_type="text/plain; charset=utf-8"):  # pragma: no cover - HTTP server plumbing
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # pragma: no cover
        pass  # keep the journal quiet on every scrape


def main():  # pragma: no cover - entry point
    server = ThreadingHTTPServer((ADDR, PORT), _Handler)
    logger.info("konzerte_bot exporter listening on %s:%d", ADDR, PORT)
    server.serve_forever()


if __name__ == "__main__":  # pragma: no cover - entry point
    main()
