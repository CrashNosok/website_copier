# Website Copier

Лёгкий Python CLI-инструмент, который обходит сайт и сохраняет его HTML, CSS, JS и все ресурсы локально — для работы в офлайн-режиме.

**Возможности:**
- Асинхронный обход с настраиваемой глубиной
- Режим Playwright — поддержка JS/SPA-сайтов через headless Chromium
- Поддержка прокси (HTTP/HTTPS с аутентификацией)
- Cookie-аутентификация
- Прогресс обхода в терминале и отдельные логи для каждого домена
- Ограничение по домену (по умолчанию только тот же домен)
- Перезапись всех URL на относительные пути — сохранённый сайт полностью самодостаточен
- Два режима работы: один URL или конфиг с отдельной глубиной для каждой страницы

---

## Требования

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (рекомендуется) **или** pip

---

## Установка

### Вариант 1 — Клонировать и использовать через `uv` (рекомендуется)

```bash
git clone https://github.com/CrashNosok/website_copier.git
cd website_copier
uv sync
```

`uv sync` автоматически создаёт виртуальное окружение в `.venv` и устанавливает все зависимости.

### Вариант 2 — Клонировать и использовать через `pip`

```bash
git clone https://github.com/CrashNosok/website_copier.git
cd website_copier
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install .
```

### Вариант 3 — Установить как глобальный CLI-инструмент через `uv tool`

```bash
uv tool install .
```

После этого команда `website-copier` доступна глобально в PATH — без активации виртуального окружения.

### Вариант 4 — Установить глобально через `pip`

```bash
pip install .
```

---

## Быстрый старт

```bash
# Сохранить example.com на глубину 1
uv run python -m website_copier --url https://example.com --depth 1

# Раздать локально
cd parsed_sites/example.com
python -m http.server 8080
# Открыть http://localhost:8080
```

> **macOS:** если возникает ошибка SSL-сертификата, выполните `pip install --upgrade certifi` и запустите снова.

---

## Использование

### Режим A — Один URL

Обход от одного стартового URL до заданной глубины.

```bash
uv run python -m website_copier --url https://example.com
uv run python -m website_copier --url https://example.com --depth 2
uv run python -m website_copier --url https://example.com --depth 0   # только страница и её прямые ресурсы
```

`--depth 0` — скачать только стартовую страницу и все ресурсы, на которые она ссылается напрямую (CSS, JS, изображения), без перехода по HTML-ссылкам.

### Режим B — Разная глубина для каждой страницы (JSON)

JSON-файл, где ключ — стартовый URL, значение — глубина обхода.

**`pages.json`:**
```json
{
  "https://example.com/":      2,
  "https://example.com/blog":  3,
  "https://example.com/about": 1
}
```

```bash
uv run python -m website_copier --pages pages.json
```

Страницы одного домена используют общий список посещённых URL — ничего не скачивается дважды.

### Режим C — Файл конфигурации TOML

Скопируйте пример конфига и отредактируйте:

```bash
cp config.example.toml config.toml
```

**`config.toml`:**
```toml
start_url = "https://example.com"
max_depth = 3
same_domain_only = true
proxy = ""                   # оставьте пустым, если прокси не нужен

[cookies]
session_id = "abc123"
auth_token = "xyz789"
```

```bash
uv run python -m website_copier --config config.toml
```

Для режима B через файл конфига укажите `pages_file` вместо `start_url`:

```toml
pages_file = "pages.json"
same_domain_only = true
```

---

## Режим Playwright (JS/SPA-сайты)

Обычный краулер скачивает статичный HTML и не выполняет JavaScript. Если сайт построен на React, Vue, Next.js и ссылки генерируются на клиенте — страницы не будут найдены.

Режим Playwright открывает каждую страницу в headless Chromium, ждёт полного рендера (включая все AJAX-запросы), и только потом извлекает ссылки.

### Установка браузера (один раз)

```bash
uv run playwright install chromium
```

### Запуск

```bash
# Флаг командной строки
uv run python -m website_copier --url https://example.com --depth 3 --playwright

# Через config.toml
use_playwright = true
```

### Когда использовать

| Тип сайта | Режим |
|-----------|-------|
| Статика, SSR (Django, Rails, WordPress) | обычный (быстрее) |
| SPA на React / Vue / Angular | `--playwright` |
| Next.js / Nuxt с SSR | обычный, но `--playwright` надёжнее |
| Сайт с авторизацией через JS | `--playwright` + cookies |

> **Производительность:** Playwright медленнее — каждая страница открывается в браузере и ждёт завершения всех сетевых запросов. Для сайта из 50 страниц ожидайте 3–5 минут вместо ~10 секунд в обычном режиме.

CSS, JS, картинки в режиме Playwright по-прежнему скачиваются через httpx — браузер используется только для HTML-страниц.

---

## Все флаги командной строки

| Флаг | Описание | По умолчанию |
|------|----------|--------------|
| `--url URL` | Стартовый URL (режим A) | — |
| `--pages FILE` | JSON-файл с `{url: глубина}` (режим B) | — |
| `--config FILE` | TOML-файл конфигурации (флаги CLI перекрывают значения из файла) | — |
| `--depth N` | Максимальная глубина обхода | `3` |
| `--proxy URL` | HTTP-прокси (`http://user:pass@host:port`) | — |
| `--playwright` | Использовать headless Chromium для JS-сайтов | выкл. |
| `--verbose`, `-v` | Подробное логирование (уровень DEBUG) | выкл. |

Флаги командной строки всегда перекрывают значения из `--config`.

---

## Прокси и аутентификация

### HTTP-прокси

```bash
uv run python -m website_copier --url https://example.com \
    --proxy "http://login:password@192.168.1.1:8080"
```

Или в `config.toml`:
```toml
proxy = "http://login:password@192.168.1.1:8080"
```

### Аутентификация через cookies

Экспортируйте cookies браузера в JSON-массив. Если файл называется `cookies.json`
и находится в текущей директории, программа загрузит его автоматически:

```json
[
  {"name": "sessionid", "value": "abc123def456", "domain": ".example.com"},
  {"name": "csrftoken", "value": "xyz", "domain": ".example.com"}
]
```

Другой путь можно указать в `config.toml`:

```toml
cookies_file = "private/browser-cookies.json"
```

```bash
uv run python -m website_copier --config config.toml --url https://mysite.com/dashboard
```

Cookies работают в обоих режимах — и с httpx, и с Playwright.

> Не добавляйте файлы cookies в Git: они могут содержать активные сессии и другие секреты.

### Прогресс и логи

Во время обхода в терминале отображается прогресс загрузки страниц, ресурсов и
перезаписи ссылок. Подробные сообщения сохраняются в `logs/<домен>/log.log`, а
предупреждения и ошибки — в `logs/<домен>/errors.log`. Каталог `logs/` не попадает в Git.

---

## Структура выходных файлов

Все файлы сохраняются в `parsed_sites/<домен>/` относительно текущей директории.

```
parsed_sites/
└── example.com/
    ├── index.html
    ├── about/
    │   └── index.html
    ├── css/
    │   └── main.css
    ├── js/
    │   └── app.js
    └── images/
        └── logo.png
```

Все внутренние URL в HTML и CSS перезаписаны на относительные пути — сайт корректно открывается из любой поддиректории. Ссылки на страницы, которые не попали в обход, автоматически заменяются на абсолютные URL реального сайта.

---

## Как раздать сохранённый сайт

```bash
# Встроенный сервер Python
cd parsed_sites/example.com
python -m http.server 8080

# npx serve (требует Node.js)
npx serve parsed_sites/example.com

# Caddy
caddy file-server --root parsed_sites/example.com --listen :8080
```

---

## Разработка

```bash
# Установить зависимости для разработки
uv sync

# Проверка типов
uv run mypy .
uv run pyright

# Запустить тесты
uv run pytest
```

---

## Справочник по конфигурации

### `config.toml` — полный пример

```toml
# ── Режим A: один стартовый URL ───────────────────────────
start_url = "https://example.com"
max_depth = 3

# ── Режим B: разная глубина для каждой страницы ───────────
# pages_file = "pages.json"

# ── Общие настройки ───────────────────────────────────────
same_domain_only = true    # не переходить по ссылкам на другие домены
proxy = ""                 # "http://user:pass@host:port" или пусто
use_playwright = false     # true — использовать headless Chromium (JS/SPA-сайты)
media = true              # скачивать изображения, аудио, видео и шрифты

# ── Cookies (для сайтов с авторизацией) ───────────────────
# cookies_file = "cookies.json"
```

### `pages.json` — полный пример

```json
{
  "https://example.com/":         2,
  "https://example.com/blog":     3,
  "https://example.com/about":    1,
  "https://example.com/contact":  0
}
```

Глубина `0` — скачать страницу и её прямые ресурсы, HTML-ссылки не обходить.

---

## Примеры

```bash
# Поверхностная копия статического сайта (2 уровня)
uv run python -m website_copier --url https://docs.example.com --depth 2

# SPA-сайт через Playwright
uv run python -m website_copier --url https://app.example.com --depth 3 --playwright

# Полный обход с прокси и cookies (через конфиг)
uv run python -m website_copier --config config.toml

# Обход отдельных разделов с разной глубиной
uv run python -m website_copier --pages pages.json --verbose

# Переопределить глубину из конфига на лету
uv run python -m website_copier --config config.toml --depth 5

# Переходить по ссылкам на другие домены
# Установить в config.toml: same_domain_only = false
uv run python -m website_copier --config config.toml
```
