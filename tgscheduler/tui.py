from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, ScrollableContainer, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Footer, Header, Input, Label, Log, Markdown, Rule, Switch

from .daemon import get_pid, reload, stop
from .storage import Job, delete_job, get_job, get_jobs, get_send_log, init_db, save_job
from .template_engine import list_templates, render


def _next_run(cron_expr: str, end_date: str | None) -> str:
    from datetime import timezone
    from apscheduler.triggers.cron import CronTrigger

    try:
        parts = cron_expr.split()
        minute, hour, day, month, dow = parts[:5]
        week = parts[5] if len(parts) == 6 else "*"
        trigger = CronTrigger(
            minute=minute, hour=hour, day=day, month=month,
            day_of_week=dow, week=week, end_date=end_date or None,
        )
        from datetime import datetime
        nxt = trigger.get_next_fire_time(None, datetime.now(timezone.utc))
        if nxt is None:
            return "— (срок истёк)"
        return nxt.astimezone().strftime("%d.%m.%Y %H:%M")
    except Exception as e:
        return f"? ({e})"


class JobDashboard(ModalScreen):
    DEFAULT_CSS = """
    JobDashboard { align: center middle; }
    #dash {
        background: $surface;
        border: thick $accent;
        width: 72;
        height: auto;
        max-height: 90%;
        padding: 0 0 1 0;
    }
    #dash_title {
        background: $accent;
        color: $text;
        text-style: bold;
        width: 100%;
        height: 3;
        content-align: center middle;
        padding: 0 2;
    }
    #dash_body { padding: 0 2; height: auto; }
    .meta_row {
        height: 1;
        margin-bottom: 0;
    }
    .meta_key { color: $text-muted; width: 20; }
    .meta_val { color: $text; }
    #preview_label {
        color: $text-muted;
        margin-top: 1;
    }
    #preview {
        background: $panel;
        border: solid $primary;
        padding: 1 2;
        margin-top: 0;
        height: auto;
    }
    #dash_footer {
        height: 3;
        align: center middle;
        padding: 0 2;
        margin-top: 1;
    }
    Button { margin: 0 1; }
    """

    BINDINGS = [
        Binding("escape", "dismiss", "Закрыть"),
        Binding("e", "edit", "Редактировать"),
    ]

    def __init__(self, job: Job) -> None:
        super().__init__()
        self.job = job

    def compose(self) -> ComposeResult:
        j = self.job
        status = "✓ включена" if j.enabled else "✗ выключена"
        target = str(j.target_id) + (f"  topic #{j.topic_id}" if j.topic_id else "")
        next_run = _next_run(j.cron_expr, j.end_date)

        # Last sent from log
        all_log = get_send_log(500)
        last = next((e for e in all_log if e.job_name == j.name), None)
        last_sent = last.sent_at if last else "ещё не отправлялось"

        # Render preview
        try:
            preview = render(j.template, j.vars)
        except Exception as e:
            preview = f"[ошибка рендера: {e}]"

        with Vertical(id="dash"):
            yield Label(f"  {j.name}  ", id="dash_title")
            with ScrollableContainer(id="dash_body"):
                def meta(key, val):
                    with Horizontal(classes="meta_row"):
                        yield Label(key, classes="meta_key")
                        yield Label(str(val), classes="meta_val")

                yield from meta("Шаблон:", j.template)
                yield from meta("Цель:", target)
                yield from meta("Расписание:", j.cron_expr)
                yield from meta("До:", j.end_date or "бессрочно")
                yield from meta("Следующий запуск:", next_run)
                yield from meta("Последняя отправка:", last_sent)
                yield from meta("Статус:", status)

                yield Rule()
                yield Label("Превью сообщения:", id="preview_label")
                yield Label(preview, id="preview")

            with Horizontal(id="dash_footer"):
                yield Button("Редактировать  [e]", id="btn_edit")
                yield Button("Закрыть  [Esc]", id="btn_close")

    @on(Button.Pressed, "#btn_close")
    def _close(self) -> None:
        self.dismiss()

    @on(Button.Pressed, "#btn_edit")
    def action_edit(self) -> None:
        self.dismiss("edit")


class JobModal(ModalScreen[bool]):
    DEFAULT_CSS = """
    JobModal {
        align: center middle;
    }
    #modal {
        background: $surface;
        border: thick $primary;
        width: 72;
        height: 80%;
        padding: 0 2 1 2;
    }
    #fields {
        height: 1fr;
        padding: 0 0 1 0;
    }
    .label {
        color: $text-muted;
        margin-top: 1;
        height: 1;
    }
    #actions {
        height: 3;
        align: left middle;
        dock: bottom;
    }
    Button { margin-right: 1; }
    """

    def __init__(self, job: Job | None = None) -> None:
        super().__init__()
        self.job = job

    def compose(self) -> ComposeResult:
        j = self.job or Job(name="", template="", target_id=0, cron_expr="")
        templates = list_templates()
        tmpl_hint = ", ".join(templates) if templates else "нет файлов в templates/"

        with Vertical(id="modal"):
            with ScrollableContainer(id="fields"):
                yield Label("Новая задача" if not self.job else f"Редактировать: {self.job.name}")

                yield Label("Название *", classes="label")
                yield Input(value=j.name, placeholder="morning_post", id="f_name")

                yield Label(f"Шаблон * ({tmpl_hint})", classes="label")
                yield Input(value=j.template, placeholder="example.j2", id="f_template")

                yield Label("Target ID * (канал/группа)", classes="label")
                yield Input(
                    value=str(j.target_id) if j.target_id else "",
                    placeholder="-1001234567890",
                    id="f_target_id",
                )

                yield Label("Topic ID (необязательно, для форумов)", classes="label")
                yield Input(
                    value=str(j.topic_id) if j.topic_id else "",
                    placeholder="42",
                    id="f_topic_id",
                )

                yield Label("Расписание cron *", classes="label")
                yield Input(value=j.cron_expr, placeholder="0 9 * * 1-5", id="f_cron")

                yield Label("Переменные JSON (для шаблона)", classes="label")
                yield Input(
                    value=json.dumps(j.vars, ensure_ascii=False) if j.vars else "{}",
                    placeholder='{"key": "value"}',
                    id="f_vars",
                )

                yield Label("Дата окончания (необязательно, ГГГГ-ММ-ДД)", classes="label")
                yield Input(
                    value=j.end_date or "",
                    placeholder="2025-12-31",
                    id="f_end_date",
                )

                yield Label("Включена", classes="label")
                yield Switch(value=j.enabled, id="f_enabled")

            with Horizontal(id="actions"):
                yield Button("Сохранить", variant="primary", id="btn_save")
                yield Button("Отмена", id="btn_cancel")

    @on(Button.Pressed, "#btn_save")
    def _save(self) -> None:
        try:
            name = self.query_one("#f_name", Input).value.strip()
            template = self.query_one("#f_template", Input).value.strip()
            target_id_s = self.query_one("#f_target_id", Input).value.strip()
            topic_id_s = self.query_one("#f_topic_id", Input).value.strip()
            cron_expr = self.query_one("#f_cron", Input).value.strip()
            vars_s = self.query_one("#f_vars", Input).value.strip() or "{}"
            end_date_s = self.query_one("#f_end_date", Input).value.strip() or None
            enabled = self.query_one("#f_enabled", Switch).value

            if not (name and template and target_id_s and cron_expr):
                self.app.notify("Заполните обязательные поля (*)", severity="error")
                return

            job = Job(
                id=self.job.id if self.job else None,
                name=name,
                template=template,
                target_id=int(target_id_s),
                topic_id=int(topic_id_s) if topic_id_s else None,
                cron_expr=cron_expr,
                vars=json.loads(vars_s),
                end_date=end_date_s,
                enabled=enabled,
            )
            save_job(job)
            reload()
            self.dismiss(True)
        except json.JSONDecodeError:
            self.app.notify("Неверный JSON в переменных", severity="error")
        except ValueError as exc:
            self.app.notify(f"Ошибка: {exc}", severity="error")

    @on(Button.Pressed, "#btn_cancel")
    def _cancel(self) -> None:
        self.dismiss(False)


LOG_FILE = Path("daemon.log")


class HistoryModal(ModalScreen):
    DEFAULT_CSS = """
    HistoryModal { align: center middle; }
    #hist_modal {
        background: $surface;
        border: thick $primary;
        width: 92%;
        height: 85%;
        padding: 0 1;
    }
    #hist_table { height: 1fr; }
    #hist_detail {
        height: 12;
        border-top: solid $primary;
        padding: 0 1;
        overflow-y: auto;
    }
    #hist_footer { height: 3; align: left middle; }
    Button { margin-right: 1; }
    """

    BINDINGS = [Binding("escape", "dismiss", "Закрыть")]

    def compose(self) -> ComposeResult:
        with Vertical(id="hist_modal"):
            yield Label("История отправок")
            yield DataTable(id="hist_table", cursor_type="row")
            yield Label("", id="hist_detail")
            with Horizontal(id="hist_footer"):
                yield Button("Закрыть", id="btn_close")

    def on_mount(self) -> None:
        t = self.query_one("#hist_table", DataTable)
        t.add_columns("Дата/время", "Задача", "Цель")
        self._load()

    def _load(self) -> None:
        t = self.query_one("#hist_table", DataTable)
        t.clear()
        self._entries = get_send_log(200)
        for e in self._entries:
            target = str(e.target_id) + (f" #{e.topic_id}" if e.topic_id else "")
            t.add_row(e.sent_at, e.job_name, target, key=str(e.id))

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        try:
            row = self.query_one("#hist_table", DataTable).get_row_at(event.cursor_row)
            # find entry by sent_at in row[0]
            sent_at = str(row[0])
            entry = next((e for e in self._entries if e.sent_at == sent_at), None)
            if entry:
                self.query_one("#hist_detail", Label).update(entry.message)
        except Exception:
            pass

    @on(Button.Pressed, "#btn_close")
    def _close(self) -> None:
        self.dismiss()


class LogModal(ModalScreen):
    DEFAULT_CSS = """
    LogModal {
        align: center middle;
    }
    #log_modal {
        background: $surface;
        border: thick $primary;
        width: 90%;
        height: 80%;
        padding: 0 1;
    }
    #log_header {
        height: 1;
        align: left middle;
        padding: 0 1;
    }
    #log_widget {
        height: 1fr;
    }
    #log_footer {
        height: 3;
        align: left middle;
    }
    Button { margin-right: 1; }
    """

    BINDINGS = [Binding("escape", "dismiss", "Закрыть")]

    def compose(self) -> ComposeResult:
        with Vertical(id="log_modal"):
            yield Label(f"Лог: {LOG_FILE}", id="log_header")
            yield Log(id="log_widget", highlight=True)
            with Horizontal(id="log_footer"):
                yield Button("Обновить", id="btn_refresh")
                yield Button("Закрыть", id="btn_close")

    def on_mount(self) -> None:
        self._load_log()
        self.set_interval(5, self._load_log)

    def _load_log(self) -> None:
        log_widget = self.query_one("#log_widget", Log)
        if not LOG_FILE.exists():
            log_widget.clear()
            log_widget.write_line("Файл daemon.log не найден. Запустите демон (клавиша S).")
            return
        lines = LOG_FILE.read_text(errors="replace").splitlines()
        log_widget.clear()
        for line in lines[-200:]:
            log_widget.write_line(line)

    @on(Button.Pressed, "#btn_refresh")
    def _refresh(self) -> None:
        self._load_log()

    @on(Button.Pressed, "#btn_close")
    def _close(self) -> None:
        self.dismiss()


class TGSchedulerApp(App):
    TITLE = "TG Scheduler"
    CSS = "DataTable { height: 1fr; }"
    BINDINGS = [
        Binding("n", "new_job", "Новая"),
        Binding("e", "edit_job", "Изменить"),
        Binding("d", "delete_job", "Удалить"),
        Binding("r", "run_now", "Запустить"),
        Binding("s", "toggle_daemon", "Демон вкл/выкл"),
        Binding("h", "show_history", "История"),
        Binding("l", "show_logs", "Логи"),
        Binding("ctrl+r", "refresh", "Обновить"),
        Binding("q", "quit", "Выход"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        yield DataTable(id="table", cursor_type="row")
        yield Footer()

    def on_mount(self) -> None:
        init_db()
        t = self.query_one(DataTable)
        t.add_columns("ID", "Название", "Шаблон", "Цель", "Расписание", "До", "Вкл")
        self._refresh_table()
        self._update_status()
        self.set_interval(10, self._update_status)

    def _update_status(self) -> None:
        pid = get_pid()
        self.sub_title = f"Демон: {'✓ PID ' + str(pid) if pid else '✗ остановлен'}"

    def _refresh_table(self) -> None:
        t = self.query_one(DataTable)
        t.clear()
        for job in get_jobs():
            target = str(job.target_id) + (f" #{job.topic_id}" if job.topic_id else "")
            t.add_row(
                str(job.id), job.name, job.template, target,
                job.cron_expr, job.end_date or "—", "✓" if job.enabled else "✗",
                key=str(job.id),
            )

    def _selected_job_id(self) -> int | None:
        t = self.query_one(DataTable)
        if t.row_count == 0:
            return None
        try:
            row = t.get_row_at(t.cursor_coordinate.row)
            return int(row[0])
        except Exception:
            return None

    @on(DataTable.RowSelected, "#table")
    def on_row_selected(self, event: DataTable.RowSelected) -> None:
        self.action_view_job()

    @work
    async def action_view_job(self) -> None:
        job_id = self._selected_job_id()
        if job_id is None:
            return
        job = get_job(job_id)
        if not job:
            return
        result = await self.push_screen_wait(JobDashboard(job))
        if result == "edit":
            if await self.push_screen_wait(JobModal(job)):
                self._refresh_table()
                self.notify("Задача обновлена")

    @work
    async def action_new_job(self) -> None:
        if await self.push_screen_wait(JobModal()):
            self._refresh_table()
            self.notify("Задача создана")

    @work
    async def action_edit_job(self) -> None:
        job_id = self._selected_job_id()
        if job_id is not None and (job := get_job(job_id)):
            if await self.push_screen_wait(JobModal(job)):
                self._refresh_table()
                self.notify("Задача обновлена")

    def action_delete_job(self) -> None:
        if (job_id := self._selected_job_id()) is not None:
            delete_job(job_id)
            reload()
            self._refresh_table()
            self.notify("Задача удалена")

    def action_run_now(self) -> None:
        if (job_id := self._selected_job_id()) is not None:
            subprocess.Popen(
                [sys.executable, "-m", "tgscheduler", "send", str(job_id)],
                start_new_session=True,
                stdout=open("daemon.log", "a"),
                stderr=subprocess.STDOUT,
            )
            self.notify(f"Отправляем задачу #{job_id}...")

    def action_toggle_daemon(self) -> None:
        if get_pid():
            stop()
            self.notify("Демон остановлен")
        else:
            subprocess.Popen(
                [sys.executable, "-m", "tgscheduler", "daemon"],
                start_new_session=True,
                stdout=open("daemon.log", "a"),
                stderr=subprocess.STDOUT,
            )
            self.notify("Демон запускается...")
        self.set_timer(1, self._update_status)

    def action_show_history(self) -> None:
        self.push_screen(HistoryModal())

    def action_show_logs(self) -> None:
        self.push_screen(LogModal())

    def action_refresh(self) -> None:
        self._refresh_table()
        self._update_status()
