# konzerte_bot 🎶

A Telegram bot that keeps you up to date with concerts and events in and around
Frankfurt, Germany. It scrapes the event pages of several venues on a schedule,
stores them in a local SQLite database, and pushes personalised recommendations,
reminders and change notifications to subscribed users.

The bot is non-commercial and fully open source (MIT). All code lives in this
repository, including the privacy policy — see [Privacy & legal](#privacy--legal).

## Features

- **Concert recommendations** based on the venues you subscribe to (`/go`, `/next`)
- **Source filters** — pick which organisers/venues you want to hear from (`/sources`)
- **Genre filters** — exclude music genres you are not interested in (`/genres`)
- **Reminders** — daily reminder if a concert you marked as interesting is today
  or within the next week
- **Change notifications** — interested users are notified automatically when an
  event's date, venue, status, etc. changes
- **Band enrichment** — band images (as Telegram stickers), genres and a Deezer
  top-track link are looked up automatically via Deezer
- **Changelog** — new features are broadcast to all users (`/changelog`)
- **GDPR-friendly** — explicit consent flow, `/mydata` (data access), `/delete`
  (right to erasure) and a public privacy policy served via `/datenschutz`
- **Admin extras** — a separate admin bot receives logs, progress bars and user
  interest notifications; `/pairings` shows events multiple users are interested in

## Available commands

| Command       | Description |
|---------------|-------------|
| `/start`      | Register and give consent |
| `/sources`    | Choose which organisers/venues you want to receive events from |
| `/genres`     | Choose which music genres you do **not** want to receive |
| `/go [n]`     | Load the next `n` unobserved concerts (default: 1) |
| `/next [n]`   | Load the next `n` concerts you are interested in (default: 100) |
| `/changelog`  | Show the latest changelog entry |
| `/datenschutz`| Show the privacy policy |
| `/mydata`     | Show all data stored about you |
| `/delete`     | Permanently delete all your stored data |
| `/pairings`   | Show events multiple users are interested in (admins only) |

## Tech stack

- **Python 3** (3.10+)
- [pyTelegramBotAPI](https://github.com/eternnoir/pyTelegramBotAPI) — Telegram Bot API
- [SQLAlchemy](https://www.sqlalchemy.org/) 2.x + [Alembic](https://alembic.sqlalchemy.org/) — ORM and schema migrations
- [requests](https://requests.readthedocs.io/) + [BeautifulSoup](https://www.crummy.com/software/BeautifulSoup/) — web scraping
- [deezer-python](https://github.com/browniebroke/deezer-python) — band image / genre / top-track lookup
- [Pillow](https://python-pillow.org/) — image resizing/conversion to WebP stickers
- [pytest](https://docs.pytest.org/) + [pytest-cov](https://pytest-cov.readthedocs.io/) — testing

## Project structure

```
konzerte_bot/
├── main.py                     # Entry point: sets up commands + starts long-polling
├── scrape_events.py            # Job entry point: daily event scraping (systemd timer)
├── send_reminders.py           # Job entry point: daily reminder (systemd timer)
├── repository.py               # Database engine/session (SQLAlchemy)
├── telegram/                   # Telegram bot logic (commands, callbacks, polls, ...)
├── web_scraping/               # Scraping + persistence + Deezer enrichment
│   ├── load_and_persist.py     # Orchestrates scraping → DB → notifications
│   ├── deezer.py               # Band image/genre/audio lookup via Deezer
│   └── scrapers/               # Per-venue scrapers (git submodule)
├── models/                     # SQLAlchemy ORM models
├── alembic/                    # Alembic migrations
├── changelog/                  # Changelog entries broadcast to users
├── setup/                      # Deployment scripts (clone, setup, deploy)
└── tests/                      # Unit + integration tests
```

> **Note:** `web_scraping/scrapers` is a **git submodule**
> ([`konzerte_bot_scrapers`](https://github.com/Simon198/konzerte_bot_scrapers)).
> It must be initialised separately (see below).

## Getting started (local development)

### 1. Clone the repository including submodules

```bash
git clone --recurse-submodules https://github.com/Simon198/konzerte_bot.git
cd konzerte_bot
```

If you already cloned without submodules:

```bash
git submodule update --init --recursive
```

### 2. Create a virtual environment and install dependencies

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -r requirements-dev.txt   # for running the tests
```

### 3. Configure environment variables

Copy the example file and fill in your tokens:

```bash
cp env.example .env
```

| Variable | Description |
|----------|-------------|
| `TOKEN` | Telegram bot API token (from [@BotFather](https://t.me/BotFather)) |
| `ADMIN_TOKEN` | Token of a second bot used to message admins |
| `ADMIN_CHAT_ID` | Chat ID(s) that receive admin messages (`;`-separated for multiple) |

Optional overrides:

| Variable | Default | Description |
|----------|---------|-------------|
| `KONZERTE_BOT_DATABASE_URL` | `sqlite:///concerts.db` | Database URL (used by app and Alembic) |
| `KONZERTE_BOT_IMAGES_DIR` | `<project>/images/bands` | Where downloaded band images are stored |

### 4. Apply the database migrations

```bash
alembic upgrade head
```

The schema is managed **exclusively** by Alembic — do not call `create_all`.

### 5. (Optional) Configure logging

Copy `config.ini.example` to `config.ini` and adjust the `log_folder` /
`log_level` as needed.

### 6. Run the bot

```bash
python main.py
```

On startup the bot:

1. Registers the command list with Telegram (`setup_bot_commands`),
2. Broadcasts the newest changelog entry if there is one,
3. Begins long-polling for messages.

The two daily jobs (event scraping, reminders) are scheduled by systemd timers
in production. To run them locally by hand:

```bash
python scrape_events.py     # daily event scraping job
python send_reminders.py    # daily reminder job
```

## Running the tests

```bash
# Unit tests only (fast, no database/network)
pytest -m unit

# Integration tests (require database and/or network access)
pytest -m integration

# Everything, with coverage
pytest --cov
```

## Production deployment (systemd)

The repository ships ready-to-use scripts for a systemd-based Linux host.
They install the bot under `/opt/konzerte_bot`, run it as a dedicated
`konzertebot` system user and keep secrets out of the repository (the `.env`
is written to `/etc/konzerte_bot/.env` with mode `600`).

### Initial setup

```bash
# 1. Create the target directory owned by you, so git runs as you (not root).
sudo install -d -o "$USER" -g "$(id -gn)" /opt/konzerte_bot

# 2. Clone the repository and its submodules using your SSH keys.
git clone --recurse-submodules git@github.com:Simon198/konzerte_bot.git /opt/konzerte_bot

# 3. Run the setup as root (forward your SSH agent so submodule ops work).
sudo -E bash /opt/konzerte_bot/setup/setup.sh
```

`setup.sh` creates the system user, virtual environment, runtime directories,
writes the secured `.env` (prompting for the tokens), applies migrations and
installs/enables/starts a hardened `konzerte_bot.service` plus two systemd
timers that run the daily jobs as one-shot services:

- `konzerte_bot.service` — the Telegram bot (long-polling).
- `konzerte_bot_scraper.timer` — daily event scraping at 17:00.
- `konzerte_bot_reminder.timer` — daily event reminders at 09:00.
- `konzerte_bot-upgrade.timer` — daily dependency upgrade at 03:00 (see below).

The bot service is configured with `Restart=always`, so systemd restarts it
automatically if it crashes. The timers are marked `Persistent=true`, so a run
missed while the machine was off is executed on boot. In addition, a
`konzerte_bot-night-sync.timer` stops the bot between 01:00 and 05:00 and
starts it again outside that window (the daily jobs still run during the day).

To supply the tokens non-interactively:

```bash
sudo -E TOKEN=... ADMIN_TOKEN=... ADMIN_CHAT_ID=... bash /opt/konzerte_bot/setup/setup.sh
# or from a file:
sudo bash /opt/konzerte_bot/setup/setup.sh --env-file /path/to/env
```

### Deploying updates

```bash
sudo bash /opt/konzerte_bot/setup/deploy.sh
```

This stops the bot, pulls the latest code (including submodules), updates
dependencies, applies migrations, restarts the bot and triggers a fresh event
scrape so the new code takes effect immediately.

### Automatic dependency upgrades (vulnerability fixes)

A nightly job keeps the Python dependencies patched against known CVEs. It runs
inside the bot's downtime window and only switches to the new versions if the
test suite passes. The job is a systemd service (`konzerte_bot-upgrade.service`)
plus timer, both defined and enabled by `setup.sh`; the logic lives in
`upgrade_dependencies.py` (like the other entry points). To run it manually:

```bash
sudo systemctl start konzerte_bot-upgrade.service     # run the upgrade now
```

What it does, every night at 03:00 (between the 01:00 stop and the 05:00 start):

1. Pulls the newest version of `main` (an error is sent to the admin bot if the
   pull fails).
2. Snapshots the current package versions as a rollback point.
3. Audits the virtualenv with [`pip-audit`](https://github.com/pypa/pip-audit)
   and upgrades **only** the packages with known vulnerabilities.
4. Records the fixed versions in `requirements.txt` (raising the `>=` floors of
   the direct dependencies and pinning any fixed transitive dependencies).
5. Runs the full test suite (`pytest`).
6. **Keeps the new versions only if every test passes**; otherwise it rolls the
   environment and `requirements.txt` back to the last known-good state.
7. On success it commits and pushes the `requirements.txt` update.
8. Leaves the bot stopped — the `konzerte_bot-night-sync.timer` starts it again
   at 05:00 with whichever version survived step 6.

Like the other services, every run writes its progress to the journal
(`journalctl -u konzerte_bot-upgrade`), to
`/var/log/konzerte_bot/application.log`, and to the admin bot, through the same
`logger.py` handlers as the rest of the application.

> **Note:** the scheduled `git pull`/`git push` run as the repository owner
> (`GIT_USER`, defaulting to the user who ran `setup.sh`). For this to work
> non-interactively from the timer, that user needs passwordless SSH access to
> the repository (a default SSH key or an available `ssh-agent`).

### Useful commands

```bash
sudo systemctl status konzerte_bot            # bot service status
sudo systemctl list-timers 'konzerte_bot*'    # show the scheduled jobs
sudo bash setup/scheduler.sh                  # show timers / run the scraper
sudo journalctl -u konzerte_bot -f            # follow bot logs
tail -f /var/log/konzerte_bot/application.log
```

## Monitoring & telemetry

The bot ships a self-hosted observability stack (Prometheus, Grafana, Loki and
Alloy, all native systemd services) that answers two questions: *is the bot
running?* (systemd state + a Telegram `getMe` heartbeat) and *how do the results
look?* (application metrics from a read-only exporter + a pre-built Grafana
dashboard). See [`monitoring/README.md`](monitoring/README.md).

To install it on the bot's host:

```bash
sudo bash /opt/konzerte_bot/monitoring/install.sh
```

The scheduled jobs record every run in a `job_runs` table (migration
`c3d4e5f6a7b8`), which the dashboard uses for per-job success/duration without
parsing logs.

## Privacy & legal

The bot handles personal data and ships a full **German GDPR privacy policy**
stored in this repository:

- [`DATENSCHUTZ.md`](DATENSCHUTZ.md) — the privacy policy (Datenschutzerklärung).
  This is the authoritative document served to users via the `/datenschutz`
  command and the consent flow, which links directly to
  [`https://github.com/Simon198/konzerte_bot/blob/main/DATENSCHUTZ.md`](DATENSCHUTZ.md).
- [`IMPRESSUM.md`](IMPRESSUM.md) — legal notice / contact (Impressum)
- [`VERARBEITUNGSVERZEICHNIS.md`](VERARBEITUNGSVERZEICHNIS.md) — record of processing activities (Art. 30 GDPR)
- [`DATENPANNE.md`](DATENPANNE.md) — data breach notification procedure

Keeping these documents in the repository means the privacy policy is versioned,
publicly auditable and always in sync with what the code actually does.

## License

[MIT](LICENSE) © 2026 Simon Heinrich
