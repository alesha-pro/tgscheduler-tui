import asyncio
import logging
import os
import signal
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from .storage import get_jobs, init_db, log_send
from .telegram_client import get_client, load_config, send_message
from .template_engine import render

PID_FILE = Path(".daemon.pid")
LOG_FILE = Path("daemon.log")

logger = logging.getLogger(__name__)


async def _run_job(client, job) -> None:
    try:
        text = render(job.template, job.vars)
        await send_message(client, job.target_id, text, job.topic_id)
        log_send(job.name, job.target_id, job.topic_id, text)
        logger.info("Job '%s' sent to %s", job.name, job.target_id)
    except Exception as exc:
        logger.error("Job '%s' failed: %s", job.name, exc)


async def _main() -> None:
    logging.basicConfig(
        filename=str(LOG_FILE),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    init_db()
    config = load_config()
    client = get_client(config)
    await client.start()

    scheduler = AsyncIOScheduler()

    def load_jobs() -> None:
        scheduler.remove_all_jobs()
        jobs = [j for j in get_jobs() if j.enabled]
        for job in jobs:
            parts = job.cron_expr.split()
            if len(parts) == 5:
                minute, hour, day, month, dow = parts
                week = "*"
            elif len(parts) == 6:
                minute, hour, day, month, dow, week = parts
            else:
                logger.error("Неверный cron у задачи '%s': %s", job.name, job.cron_expr)
                continue
            scheduler.add_job(
                _run_job,
                CronTrigger(
                    minute=minute, hour=hour, day=day, month=month,
                    day_of_week=dow, week=week,
                    end_date=job.end_date or None,
                ),
                args=[client, job],
                id=str(job.id),
                name=job.name,
            )
        logger.info("Loaded %d jobs", len(jobs))

    load_jobs()
    scheduler.start()

    PID_FILE.write_text(str(os.getpid()))
    logger.info("Daemon started, PID=%d", os.getpid())

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, stop_event.set)
    loop.add_signal_handler(signal.SIGINT, stop_event.set)
    loop.add_signal_handler(signal.SIGHUP, load_jobs)

    try:
        await stop_event.wait()
    finally:
        scheduler.shutdown(wait=False)
        PID_FILE.unlink(missing_ok=True)
        await client.disconnect()
        logger.info("Daemon stopped")


def start() -> None:
    print("Демон запускается... (логи: daemon.log, остановить: Ctrl+C)")
    asyncio.run(_main())
    print("Демон остановлен.")


def get_pid() -> int | None:
    if not PID_FILE.exists():
        return None
    try:
        pid = int(PID_FILE.read_text().strip())
        os.kill(pid, 0)
        return pid
    except (ValueError, ProcessLookupError, PermissionError):
        PID_FILE.unlink(missing_ok=True)
        return None


def stop() -> bool:
    pid = get_pid()
    if pid:
        os.kill(pid, signal.SIGTERM)
        return True
    return False


def reload() -> bool:
    pid = get_pid()
    if pid:
        os.kill(pid, signal.SIGHUP)
        return True
    return False
