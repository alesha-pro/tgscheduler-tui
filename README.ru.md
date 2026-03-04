# tgscheduler

Планировщик Telegram-сообщений с терминальным интерфейсом. Отправляет сообщения в каналы, группы и топики форумов через MTProto. Поддерживает Jinja2-шаблоны, cron-расписания и фоновый демон.

> 🇬🇧 [English documentation](README.md)

---

## Возможности

- **TUI-интерфейс** на [Textual](https://github.com/Textualize/textual) — управление задачами прямо в терминале
- **Jinja2-шаблоны** — параметризованные сообщения с форматированием дат и условными секциями
- **Cron-расписание** с поддержкой «через неделю» (расширенный 6-польный синтаксис)
- **Топики форумов** (треды в супергруппах Telegram)
- **Фоновый демон** — продолжает работу после закрытия TUI, перезагружает задачи по `SIGHUP`
- **История отправок** — каждое отправленное сообщение сохраняется в SQLite с полным текстом
- **Дашборд задачи** — нажми Enter для превью сообщения и времени следующего запуска
- **Глобальная установка** через `uv tool install`

---

## Требования

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) (рекомендуется) или pip
- Аккаунт Telegram с API-ключами с [my.telegram.org](https://my.telegram.org)
- Telethon `StringSession` для вашего аккаунта

---

## Установка

```bash
# Клонировать репозиторий
git clone https://github.com/your-username/tgscheduler.git
cd tgscheduler

# Глобальная установка (рекомендуется)
uv tool install .

# Или в локальный venv
uv sync
```

---

## Настройка

### 1. Получить API-ключи Telegram

Войдите на [my.telegram.org](https://my.telegram.org) и создайте приложение. Скопируйте `api_id` и `api_hash`.

### 2. Создать сессию

Выполните один раз для авторизации:

```python
from telethon.sync import TelegramClient
from telethon.sessions import StringSession

api_id = 12345678
api_hash = "your_api_hash"

with TelegramClient(StringSession(), api_id, api_hash) as client:
    print(client.session.save())
```

Сохраните напечатанную строку в файл (например, `keys/mtproto.session`).

### 3. Конфигурация

```bash
cp config.example.yaml config.yaml
# Заполните api_id, api_hash и session_path
```

По умолчанию данные хранятся в `~/.tgscheduler/`. Можно переопределить:

```bash
export TGSCHEDULER_HOME=/путь/к/вашей/директории
# или для каждой команды:
tgscheduler -C /путь/к/директории tui
```

При первом запуске автоматически создаётся структура директорий:
```
~/.tgscheduler/
├── config.yaml        ← заполните свои данные
├── keys/
│   └── mtproto.session
├── templates/         ← ваши .j2 шаблоны
├── scheduler.db       ← создаётся автоматически
└── daemon.log         ← создаётся автоматически
```

---

## Использование

```bash
tgscheduler tui          # открыть TUI
tgscheduler daemon       # запустить демон (в foreground; для фона — клавиша S в TUI)
tgscheduler list-chats   # список чатов для получения Target ID
tgscheduler send <id>    # отправить задачу немедленно
```

### Горячие клавиши TUI

| Клавиша | Действие |
|---------|----------|
| `Enter` | Дашборд задачи (превью + следующий запуск) |
| `n` | Новая задача |
| `e` | Редактировать выбранную |
| `d` | Удалить выбранную |
| `r` | Отправить сейчас |
| `s` | Запустить / остановить демон |
| `h` | История отправок |
| `l` | Лог демона |
| `Ctrl+R` | Обновить |
| `q` | Выход |

---

## Шаблоны

Шаблоны хранятся в директории `templates/` и используют синтаксис [Jinja2](https://jinja.palletsprojects.com/).

**Доступные переменные:**
- `{{ now }}` — текущий объект `datetime`
- `{{ now | strftime('%d.%m.%Y') }}` — отформатированная дата
- Любые пользовательские переменные из поля JSON в настройках задачи

**Пример — `templates/announcement.j2`:**

```jinja2
📢 Собрание {{ now | strftime('%d.%m.%Y') }}

{% if location %}📍 {{ location }}{% endif %}

Приходи!
```

**Переменные задачи (JSON):**
```json
{"location": "Ленинградская 29Д, 2 этаж"}
```

---

## Cron-выражения

Поддерживается стандартный 5-польный cron и опциональное 6-е поле для **номера ISO-недели** (удобно для расписания «через неделю»):

```
МИН  ЧАС  ДЕНЬ  МЕС  ДН_НЕД  [НЕДЕЛЯ]
 0    10    *     *     1      2/2
 │     │              ПН      └── каждая чётная неделя (через понедельник)
 └─────┴── 10:00
```

| Выражение | Значение |
|-----------|----------|
| `0 9 * * 1-5` | 9:00 по будням |
| `0 10 * * 0` | 10:00 каждое воскресенье |
| `0 10 * * 1 2/2` | 10:00 через понедельник (чётные ISO-недели) |
| `0 10 * * 1 1/2` | 10:00 через понедельник (нечётные ISO-недели) |

---

## Разработка

```bash
git clone https://github.com/your-username/tgscheduler.git
cd tgscheduler
uv sync

# Запуск из исходников
uv run tgscheduler tui

# После изменений кода — переустановить глобальный инструмент
uv tool install . --reinstall
```

---

## Лицензия

MIT
