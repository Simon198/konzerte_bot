#!/usr/bin/env bash
#
# konzerte_bot — monitoring stack setup (Prometheus + Grafana + Loki + Alloy)
#
# Installs and configures a self-hosted observability stack on this systemd
# host, next to the bot's existing native services:
#
#   * prometheus             — metrics store + scraper (port 9090)
#   * prometheus-node-exporter — host + systemd metrics (port 9100)
#   * konzerte_bot_exporter  — bot metrics from the SQLite DB (port 9101)
#   * grafana                — dashboards (port 3000)
#   * loki                   — log store (port 3100)
#   * alloy                  — ships the journal logs to Loki (replaces promtail)
#   * konzerte_bot-heartbeat — Telegram getMe check, every minute
#
# Run as root on the same host that runs the bot:
#
#     sudo bash /opt/konzerte_bot/monitoring/install.sh
#
# Prerequisites: the bot must already be deployed (setup.sh), so that
# /opt/konzerte_bot/.venv and /var/lib/konzerte_bot exist. Apply the app's
# migrations afterwards so the ``job_runs`` table exists:
#
#     sudo -E bash /opt/konzerte_bot/setup/deploy.sh   # or: alembic upgrade head

set -euo pipefail

# ── Paths ──────────────────────────────────────────────────────────────────
# Resolve this script's directory. ``BASH_SOURCE`` is preferred (it stays
# correct even when the script is sourced) but is only set under bash, so fall
# back to ``$0`` when it is absent.
if [ -n "${BASH_SOURCE:-}" ]; then
    SCRIPT_PATH="${BASH_SOURCE[0]}"
else
    SCRIPT_PATH="$0"
fi
MONITORING_DIR="$(cd "$(dirname "$SCRIPT_PATH")" && pwd)"
APP_DIR="$(dirname "$MONITORING_DIR")"
VENV_DIR="$APP_DIR/.venv"
SERVICE_USER="konzertebot"

say()  { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }
warn() { printf '\n\033[1;33mWARNING: %s\033[0m\n' "$*"; }
die()  { printf '\n\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

# Sanity check: the config files must sit next to this script. If this fails,
# the script was run from the wrong directory or via stdin; use the full path.
[[ -f "$MONITORING_DIR/prometheus/prometheus.yml" ]] || die \
    "Could not locate the monitoring config files (looked in '$MONITORING_DIR'). Run it by its full path: sudo bash /opt/konzerte_bot/monitoring/install.sh"

if [[ $EUID -ne 0 ]]; then
    die "This script must be run as root. Try: sudo bash $MONITORING_DIR/install.sh"
fi
command -v systemctl >/dev/null 2>&1 || die "systemctl not found; requires a systemd-based distribution."
command -v apt-get >/dev/null 2>&1 || die "apt-get not found; this script supports Debian/Ubuntu only."

[[ -d "$APP_DIR/.git" ]] || die "No git repository at $APP_DIR. Deploy the bot first (setup/setup.sh)."
[[ -x "$VENV_DIR/bin/python" ]] || warn "$VENV_DIR/bin/python not found — the exporter service will fail until the bot is set up."

# ── Install prerequisites ──────────────────────────────────────────────────
say "Installing prerequisite packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update
# ``curl`` is used by the heartbeat check (konzerte_bot-heartbeat.sh).
apt-get install -y apt-transport-https wget curl gnupg

# ── Grafana apt repository (grafana, loki, alloy) ───────────────────────────
say "Adding the Grafana apt repository"
install -d -m 0755 /etc/apt/keyrings
# Grafana now serves its repository signing key as an armored ``.asc`` file
# (``gpg-full.key``); apt's ``signed-by`` reads it directly, no ``gpg --dearmor``.
wget -q -O /etc/apt/keyrings/grafana.asc https://apt.grafana.com/gpg-full.key
chmod 0644 /etc/apt/keyrings/grafana.asc
# Only the stable repository is added (beta/nightly are not for a production
# bot). The guard keeps re-runs idempotent.
SOURCES_LIST="/etc/apt/sources.list.d/grafana.list"
if [[ ! -f "$SOURCES_LIST" ]] || ! grep -Fq "https://apt.grafana.com stable main" "$SOURCES_LIST"; then
    echo "deb [signed-by=/etc/apt/keyrings/grafana.asc] https://apt.grafana.com stable main" \
        >> "$SOURCES_LIST"
fi
apt-get update

# ── Install the daemons ─────────────────────────────────────────────────────
say "Installing the monitoring daemons"
apt-get install -y \
    prometheus \
    prometheus-node-exporter \
    grafana \
    loki \
    alloy

# Debian ships unrelated packages named ``loki`` (an MCMC tool); make sure the
# Grafana ones actually landed, otherwise the service units below will be missing.
for bin in loki alloy; do
    command -v "$bin" >/dev/null 2>&1 \
        || warn "'$bin' binary not found — the Grafana package may not have installed (package name conflict)."
done

# ── Prometheus ──────────────────────────────────────────────────────────────
say "Configuring Prometheus"
install -m 0644 "$MONITORING_DIR/prometheus/prometheus.yml" /etc/prometheus/prometheus.yml

# ── node_exporter (systemd + textfile collectors) ───────────────────────────
say "Configuring node_exporter"
install -m 0644 "$MONITORING_DIR/node_exporter/default" /etc/default/prometheus-node-exporter
install -d -m 0755 /var/lib/node_exporter/textfile_collector

# ── Loki ────────────────────────────────────────────────────────────────────
say "Configuring Loki"
install -m 0644 "$MONITORING_DIR/loki/loki-config.yml" /etc/loki/config.yml
# The Grafana ``loki`` package does not always create its ``loki`` system user
# (and Debian's unrelated ``loki`` package never does). Create the user if it is
# missing; the data directory is created regardless and only chowned to ``loki``
# when the user exists, so ownership details can never abort the install.
if ! id loki >/dev/null 2>&1; then
    useradd --system --no-create-home --shell /usr/sbin/nologin loki 2>/dev/null || true
fi
install -d -m 0755 /var/lib/loki
if id loki >/dev/null 2>&1; then
    chown -R loki /var/lib/loki
fi

# ── Alloy (journal → Loki) ──────────────────────────────────────────────────
say "Configuring Alloy"
install -m 0644 "$MONITORING_DIR/alloy/config.alloy" /etc/alloy/config.alloy
# Alloy runs as its own user and needs read access to the systemd journal.
if id alloy >/dev/null 2>&1; then
    usermod -a -G systemd-journal alloy
fi

# ── Grafana ─────────────────────────────────────────────────────────────────
say "Configuring Grafana (datasources + dashboard)"
install -d -m 0755 /etc/grafana/provisioning/datasources
install -d -m 0755 /etc/grafana/provisioning/dashboards
install -m 0644 \
    "$MONITORING_DIR/grafana/provisioning/datasources/datasources.yml" \
    /etc/grafana/provisioning/datasources/datasources.yml
install -m 0644 \
    "$MONITORING_DIR/grafana/provisioning/dashboards/dashboards.yml" \
    /etc/grafana/provisioning/dashboards/dashboards.yml
install -d -o grafana -g grafana -m 0755 /var/lib/grafana/dashboards
install -m 0644 \
    "$MONITORING_DIR/grafana/dashboards/konzerte_bot.json" \
    /var/lib/grafana/dashboards/konzerte_bot.json
chown grafana:grafana /var/lib/grafana/dashboards/konzerte_bot.json

# ── Bot metrics exporter (systemd service) ──────────────────────────────────
say "Installing the bot metrics exporter service"
install -m 0644 \
    "$MONITORING_DIR/exporter/konzerte_bot_exporter.service" \
    /etc/systemd/system/konzerte_bot_exporter.service

# ── Heartbeat (Telegram getMe check, every minute) ──────────────────────────
say "Installing the heartbeat check"
install -m 0755 "$MONITORING_DIR/heartbeat/konzerte_bot-heartbeat.sh" \
    /usr/local/bin/konzerte_bot-heartbeat
install -m 0644 "$MONITORING_DIR/heartbeat/konzerte_bot-heartbeat.service" \
    /etc/systemd/system/konzerte_bot-heartbeat.service
install -m 0644 "$MONITORING_DIR/heartbeat/konzerte_bot-heartbeat.timer" \
    /etc/systemd/system/konzerte_bot-heartbeat.timer

# ── Enable & start ──────────────────────────────────────────────────────────
say "Enabling and starting the monitoring services"
systemctl daemon-reload

# Enable everything so it starts on boot.
systemctl enable prometheus.service prometheus-node-exporter.service grafana-server.service \
    loki.service alloy.service konzerte_bot_exporter.service konzerte_bot-heartbeat.timer

# ``apt-get install`` already started these daemons with their default configs;
# restart them so they pick up the config files written above. Grafana in
# particular only reads its provisioning files at startup.
systemctl restart prometheus.service prometheus-node-exporter.service grafana-server.service \
    loki.service alloy.service konzerte_bot_exporter.service

systemctl start konzerte_bot-heartbeat.timer

say "Monitoring stack installed"
cat <<'MSG'

Dashboards:  http://<host>:3000   (default login admin/admin — change it)
Prometheus:  http://<host>:9090
Exporter:    http://127.0.0.1:9101/metrics
Loki:        http://<host>:3100

Next steps:
  * Change the Grafana admin password:  grafana-cli admin reset-admin-password <new>
  * Apply the app migration so the job_runs table exists (run deploy.sh, or:
        sudo -E bash /opt/konzerte_bot/setup/deploy.sh
    The exporter serves the other metrics even before the table exists.
  * Open Grafana → Dashboards → "Konzerte Bot".

Quick health checks:
  systemctl status prometheus grafana-server loki alloy konzerte_bot_exporter
  curl -s http://127.0.0.1:9101/metrics | head -40
MSG
