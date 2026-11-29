"""Integration tests for the monitoring metrics exporter (database queries)."""

from datetime import date, datetime

import pytest

from models.band import Band
from models.event import Event, Source
from models.job_run import JobRun
from models.user import User
from monitoring.exporter import metrics_exporter

pytestmark = pytest.mark.integration


class TestCollect:
    def test_renders_core_metrics(self, session):
        session.add(User(id=1, chat_id=100, consent_given=True, is_admin=True))
        session.add(
            Event(
                dto_id="1",
                source=Source.BATSCHKAPP,
                band=Band(name="Band A"),
                city="F",
                location="L",
                event_date=date(2099, 1, 1),
            )
        )
        session.commit()

        text = metrics_exporter.render(metrics_exporter.collect(session))

        assert "konzerte_bot_up 1\n" in text
        assert "konzerte_bot_users 1\n" in text
        assert "konzerte_bot_users_consented 1\n" in text
        assert "konzerte_bot_users_admins 1\n" in text
        assert "konzerte_bot_events 1\n" in text
        assert 'konzerte_bot_events_by_source{source="Batschkapp"} 1\n' in text
        assert "konzerte_bot_events_upcoming 1\n" in text
        assert "konzerte_bot_bands 1\n" in text

    def test_renders_job_run_metrics(self, session):
        session.add(
            JobRun(
                job="scrape",
                started_at=datetime(2026, 11, 29, 12, 0, 0),
                finished_at=datetime(2026, 11, 29, 12, 1, 0),
                status="success",
                duration_seconds=60.0,
            )
        )
        session.commit()

        text = metrics_exporter.render(metrics_exporter.collect(session))

        assert 'konzerte_bot_job_runs_total{job_name="scrape",status="success"} 1\n' in text
        assert 'konzerte_bot_job_last_success{job_name="scrape"} 1\n' in text
        assert 'konzerte_bot_job_last_duration_seconds{job_name="scrape"} 60.0\n' in text
