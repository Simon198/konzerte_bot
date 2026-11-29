"""Unit tests for the monitoring metrics exporter (pure formatting helpers)."""

from monitoring.exporter import metrics_exporter


class TestFormatValue:
    def test_int(self):
        assert metrics_exporter._format_value(3) == "3"

    def test_float(self):
        assert metrics_exporter._format_value(1.5) == "1.5"

    def test_bool(self):
        assert metrics_exporter._format_value(True) == "1"
        assert metrics_exporter._format_value(False) == "0"


class TestEscape:
    def test_escapes_quotes_and_newlines(self):
        assert metrics_exporter._escape('a"b\nc') == 'a\\"b\\nc'


class TestRender:
    def test_groups_help_and_type_once_per_metric(self):
        samples = [
            metrics_exporter.Sample("metric_x", "help for metric_x", 1),
            metrics_exporter.Sample("metric_x", "help for metric_x", 2, labels={"k": "v"}),
        ]
        text = metrics_exporter.render(samples)

        assert text.count("# HELP metric_x help for metric_x") == 1
        assert text.count("# TYPE metric_x gauge") == 1
        assert "metric_x 1\n" in text
        assert 'metric_x{k="v"} 2\n' in text
