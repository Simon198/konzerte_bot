from dotenv import load_dotenv

load_dotenv()

# Configures the root logging handlers (Telegram admin + rotating file).
import logger
import telegram.remind_events
import telemetry


if __name__ == "__main__":
    with telemetry.record_job_run("reminder") as run:
        if not telegram.remind_events.remind_events():
            run.status = "error"
            run.detail = "remind_events returned False"
