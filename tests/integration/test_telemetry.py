"""Integration tests for ``telemetry`` (job-run recording)."""

import pytest
from sqlalchemy import select

import telemetry
from models.job_run import JobRun

pytestmark = pytest.mark.integration


class TestRecordJobRun:
    def test_records_success(self, wire):
        wire(telemetry)
        with telemetry.record_job_run("scrape"):
            pass

        run = telemetry.session.scalar(select(JobRun))
        assert run.job == "scrape"
        assert run.status == "success"
        assert run.finished_at is not None
        assert run.duration_seconds is not None

    def test_records_error_and_reraises(self, wire):
        wire(telemetry)
        with pytest.raises(RuntimeError):
            with telemetry.record_job_run("scrape"):
                raise RuntimeError("boom")

        run = telemetry.session.scalar(select(JobRun))
        assert run.status == "error"
        assert "boom" in run.detail

    def test_caller_can_mark_failure(self, wire):
        wire(telemetry)
        with telemetry.record_job_run("scrape") as run:
            run.status = "error"
            run.detail = "load_and_persist_events returned False"

        persisted = telemetry.session.scalar(select(JobRun))
        assert persisted.status == "error"
        assert persisted.detail == "load_and_persist_events returned False"
