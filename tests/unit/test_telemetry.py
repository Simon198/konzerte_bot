"""Unit tests for ``telemetry``.

``record_job_run`` is the module's only function and writes to the database, so
its body is marked ``# pragma: no cover`` and exercised by the integration
tests. This test only verifies the documented contract — that calling it yields
a context manager — without entering it (which is what would touch the DB).
"""

from contextlib import AbstractContextManager

import telemetry


def test_record_job_run_returns_a_context_manager():
    assert isinstance(telemetry.record_job_run("scrape"), AbstractContextManager)
