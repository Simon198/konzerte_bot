#!/usr/bin/env bash
#
# konzerte_bot — heartbeat for the monitoring stack.
#
# Writes a few ad-hoc metrics into node_exporter's textfile collector directory,
# so Prometheus can scrape them:
#   * whether the bot service is active (systemd),
#   * whether the bot's Telegram token still works (getMe) and its latency.
#
# Triggered every minute by konzerte_bot-heartbeat.timer. Runs as root so it can
# read the secured /etc/konzerte_bot/.env (mode 600).

set -euo pipefail

TEXTFILE_DIR="${TEXTFILE_DIR:-/var/lib/node_exporter/textfile_collector}"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT

# Read the bot token from the secured env file.
TOKEN="$(sed -n 's/^TOKEN=//p' /etc/konzerte_bot/.env 2>/dev/null | head -n1 || true)"

# 1. Bot service state. node_exporter's systemd collector also exposes this,
#    but a plain 0/1 is convenient for dashboard stats and alert rules.
if systemctl is-active --quiet konzerte_bot.service 2>/dev/null; then
    active=1
else
    active=0
fi
printf 'konzerte_bot_heartbeat_active_state %d\n' "$active" > "$TMP"

# 2. Telegram getMe — proves the token still works and Telegram is reachable.
if [[ -n "$TOKEN" ]] && command -v curl >/dev/null 2>&1; then
    start_ms="$(date +%s%3N)"
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 \
        "https://api.telegram.org/bot${TOKEN}/getMe")"
    now_ms="$(date +%s%3N)"
    latency_ms=$(( now_ms - start_ms ))

    if [[ "$code" == "200" ]]; then
        printf 'konzerte_bot_telegram_getme_success 1\n' >> "$TMP"
    else
        printf 'konzerte_bot_telegram_getme_success 0\n' >> "$TMP"
    fi
    printf 'konzerte_bot_telegram_getme_latency_ms %d\n' "$latency_ms" >> "$TMP"
fi

# Atomically replace the collector file (world-readable so node_exporter's user
# can read it regardless of which account the service runs under).
install -d -m 0755 "$TEXTFILE_DIR"
install -m 0644 "$TMP" "$TEXTFILE_DIR/konzerte_bot.prom"
