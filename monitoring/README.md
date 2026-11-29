# Monitoring & telemetry

A self-hosted observability stack for the Konzerte Bot, installed **natively
under systemd** (no Docker) alongside the bot's existing services. It answers
two questions:

1. **Is the bot running?** — systemd unit state (via node_exporter) plus a
   minute-by-minute Telegram `getMe` heartbeat.
2. **How do the results look?** — application metrics scraped from the SQLite
   database and a Grafana dashboard.

## Architecture

```
                         ┌─────────────────────────────┐
  scrape_events.py ─────▶│  job_runs table (SQLite)    │
  send_reminders.py ─────┤                             │
                         └──────────────┬──────────────┘
                                        │ read-only
                        ┌───────────────▼────────────────┐
                        │ konzerte_bot_exporter :9101    │──┐
                        └────────────────────────────────┘  │  scrape
   systemd units ──────▶ node_exporter :9100 (systemd) ─────┤
   heartbeat.sh ───────▶ textfile collector (.prom) ────────┤
                                                             ▼
                                                     Prometheus :9090 ──▶ Grafana :3000
   journald ──────▶ Alloy ──▶ Loki :3100 ──────────────────────────────────┘
```

| Component | What it provides |
|-----------|------------------|
| `prometheus` | Metrics store + scraper |
| `prometheus-node-exporter` | Host metrics + systemd unit states, restarts, timers |
| `konzerte_bot_exporter` | Bot metrics read from the DB (`users`, `events per source`, `job runs`, `DB size`) |
| `konzerte_bot-heartbeat` | `getMe` check → is the Telegram API reachable with the real token |
| `loki` | Log store |
| `alloy` | Ships journald logs to Loki (Promtail is EOL, so Alloy is used) |
| `grafana` | Pre-provisioned "Konzerte Bot" dashboard |

## Installing

On the host that runs the bot (as root):

```bash
sudo bash /opt/konzerte_bot/monitoring/install.sh
```

The script adds Grafana's apt repository and installs everything. It expects
the bot to be deployed already (`/opt/konzerte_bot/.venv` and
`/var/lib/konzerte_bot` from `setup/setup.sh`).

After installing, deploy the app so the new `job_runs` table is created:

```bash
sudo -E bash /opt/konzerte_bot/setup/deploy.sh
```

> The exporter serves all other metrics even before the table exists; only the
> job-run metrics are skipped until then.

Then open Grafana at `http://<host>:3000` (default login `admin`/`admin`) and
change the password:

```bash
sudo grafana-cli admin reset-admin-password 'a-strong-password'
```

## Telemetry: the `job_runs` table

The scheduled jobs (`scrape_events.py`, `send_reminders.py`) now record every
run in the `job_runs` table (schema managed by Alembic, migration
`c3d4e5f6a7b8`). Each row records the job name, start/finish time, duration and
success/failure status. This is the source of the dashboard's "last run" stats
and the `konzerte_bot_job_*` metrics — no log parsing needed.

## Metrics

### From the exporter (`konzerte_bot_exporter`)

| Metric | Meaning |
|--------|---------|
| `konzerte_bot_up` | Exporter read the DB successfully |
| `konzerte_bot_users` / `_consented` / `_admins` | User counts |
| `konzerte_bot_events` / `_upcoming` | Stored and upcoming events |
| `konzerte_bot_events_by_source{source=...}` | Events per venue |
| `konzerte_bot_bands` / `_genres` / `_interests` / `_observed` | Data volumes |
| `konzerte_bot_db_size_bytes` | SQLite file size |
| `konzerte_bot_job_runs_total{job_name,status}` | Job runs by outcome |
| `konzerte_bot_job_last_run_timestamp_seconds{job_name}` | Last run start time |
| `konzerte_bot_job_last_duration_seconds{job_name}` | Last run duration |
| `konzerte_bot_job_last_success{job_name}` | 1/0 success flag |

### From node_exporter

| Metric | Meaning |
|--------|---------|
| `node_systemd_unit_state{name="konzerte_bot.service",state="active"}` | Bot service active |
| `node_systemd_service_restart_total{name="konzerte_bot.service"}` | Restart count |
| `konzerte_bot_heartbeat_active_state` | 1/0 service state (textfile) |
| `konzerte_bot_telegram_getme_success` | 1/0 — token still works |
| `konzerte_bot_telegram_getme_latency_ms` | getMe latency |

## Adding alerting

Grafana alert rules can be created against any of the metrics above, e.g.:

- `konzerte_bot_telegram_getme_success == 0` for 5m → the bot is unreachable.
- `node_systemd_unit_state{name="konzerte_bot.service",state="active"} == 0` → the bot stopped.
- `konzerte_bot_job_last_success == 0` → a scheduled job failed.

## File layout

```
monitoring/
├── install.sh                                  # native apt/systemd installer
├── exporter/
│   ├── metrics_exporter.py                     # Prometheus exporter (Python, stdlib)
│   └── konzerte_bot_exporter.service           # systemd unit
├── heartbeat/
│   ├── konzerte_bot-heartbeat.sh               # getMe check → textfile metrics
│   ├── konzerte_bot-heartbeat.service
│   └── konzerte_bot-heartbeat.timer            # every minute
├── prometheus/prometheus.yml                   # scrape config
├── node_exporter/default                       # ARGS (systemd + textfile collectors)
├── loki/loki-config.yml                        # single-binary filesystem config
├── alloy/config.alloy                          # journald → Loki
└── grafana/
    ├── provisioning/datasources/datasources.yml
    ├── provisioning/dashboards/dashboards.yml
    └── dashboards/konzerte_bot.json            # pre-built dashboard
```
