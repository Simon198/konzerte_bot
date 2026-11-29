from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from . import Base


class JobRun(Base):
    """A single execution of a scheduled job (scrape, reminder, ...).

    Written by the job entry points (``scrape_events.py``, ``send_reminders.py``)
    via :mod:`telemetry` and read by the monitoring exporter, so the dashboard
    can show how often each job ran, whether it succeeded and how long it took —
    without parsing logs.
    """

    __tablename__ = "job_runs"

    id: Mapped[int] = mapped_column(Integer(), primary_key=True)
    job: Mapped[str] = mapped_column(String(), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    status: Mapped[str] = mapped_column(String(), nullable=False)
    duration_seconds: Mapped[float | None] = mapped_column(Float(), nullable=True)
    detail: Mapped[str | None] = mapped_column(String(), nullable=True)
