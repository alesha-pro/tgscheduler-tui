import asyncio
import os
import sys
from pathlib import Path

import click

_DEFAULT_HOME = Path.home() / ".tgscheduler"


_CONFIG_TEMPLATE = """\
api_id: YOUR_API_ID
api_hash: "YOUR_API_HASH"
session_path: "keys/mtproto.session"
"""


def _resolve_home(home: str | None) -> Path:
    """Определяет рабочую директорию и переходит в неё."""
    path = Path(home) if home else Path(os.environ.get("TGSCHEDULER_HOME", _DEFAULT_HOME))
    path.mkdir(parents=True, exist_ok=True)
    (path / "templates").mkdir(exist_ok=True)
    (path / "keys").mkdir(exist_ok=True)
    config = path / "config.yaml"
    if not config.exists():
        config.write_text(_CONFIG_TEMPLATE)
        click.echo(f"Создана конфигурация: {config}")
        click.echo("Заполни api_id и api_hash, затем положи session-файл в keys/")
    os.chdir(path)
    return path


@click.group()
@click.option(
    "--home", "-C",
    default=None,
    envvar="TGSCHEDULER_HOME",
    help=f"Рабочая директория (по умолчанию: ~/.tgscheduler)",
    metavar="DIR",
)
@click.pass_context
def cli(ctx: click.Context, home: str | None) -> None:
    """TG Scheduler — планировщик Telegram-сообщений"""
    ctx.ensure_object(dict)
    ctx.obj["home"] = _resolve_home(home)


@cli.command()
def tui() -> None:
    """Открыть TUI интерфейс"""
    from .tui import TGSchedulerApp
    TGSchedulerApp().run()


@cli.command()
def daemon() -> None:
    """Запустить демон планировщика (фоновый процесс)"""
    from .daemon import start
    start()


@cli.command()
@click.argument("job_id", type=int)
def send(job_id: int) -> None:
    """Немедленно отправить сообщение по задаче JOB_ID"""
    async def _run() -> None:
        from .storage import get_job, init_db
        from .telegram_client import get_client, load_config, send_message
        from .template_engine import render

        init_db()
        job = get_job(job_id)
        if not job:
            click.echo(f"Задача #{job_id} не найдена", err=True)
            sys.exit(1)

        config = load_config()
        client = get_client(config)
        await client.start()
        try:
            text = render(job.template, job.vars)
            await send_message(client, job.target_id, text, job.topic_id)
            click.echo("Отправлено!")
        finally:
            await client.disconnect()

    asyncio.run(_run())


@cli.command("list-chats")
def list_chats() -> None:
    """Список доступных чатов (чтобы узнать Target ID)"""
    async def _run() -> None:
        from .telegram_client import get_client, list_dialogs, load_config

        config = load_config()
        client = get_client(config)
        await client.start()
        try:
            dialogs = await list_dialogs(client)
            click.echo(f"{'ID':>20}  {'Тип':<20}  Название")
            click.echo("-" * 60)
            for chat_id, title, chat_type in dialogs:
                click.echo(f"{chat_id:>20}  {chat_type:<20}  {title}")
        finally:
            await client.disconnect()

    asyncio.run(_run())


def main() -> None:
    cli()
