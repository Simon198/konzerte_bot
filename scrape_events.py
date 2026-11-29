from dotenv import load_dotenv

load_dotenv()

# Configures the root logging handlers (Telegram admin + rotating file).
import logger
import telemetry
import web_scraping


if __name__ == "__main__":
    with telemetry.record_job_run("scrape") as run:
        if not web_scraping.load_and_persist_events():
            run.status = "error"
            run.detail = "load_and_persist_events returned False"
