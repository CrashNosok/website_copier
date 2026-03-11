# Website Copier

A lightweight Python CLI tool that crawls a website and saves its HTML, CSS, JS, and assets locally so the site can be served offline.

**Features:**
- Async crawling with configurable depth
- Proxy support (HTTP/HTTPS with auth)
- Cookie-based authentication
- Domain restriction (same-domain only by default)
- Rewrites all URLs to relative local paths so the saved site is fully self-contained
- Two operation modes: single URL or per-page depth config

---

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (recommended) **or** pip

---

## Installation

### Option 1 — Clone and use with `uv` (recommended)

```bash
git clone <repo-url>
cd website_copier
uv sync
```

That's it. `uv sync` creates a virtual environment at `.venv` and installs all dependencies automatically.

### Option 2 — Clone and use with `pip`

```bash
git clone <repo-url>
cd website_copier
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install .
```

### Option 3 — Install directly from source as a CLI tool (uv tool)

```bash
uv tool install .
```

After this `website-copier` is available globally in your PATH without activating a virtual environment.

### Option 4 — Install directly from source as a CLI tool (pip, global)

```bash
pip install .
```

---

## Quick Start

```bash
# Save example.com up to depth 1
uv run python -m website_copier --url https://example.com --depth 1

# Serve it locally
cd parsed_sites/example.com
python -m http.server 8080
# Open http://localhost:8080
```

> **macOS note:** if you get an SSL certificate error, run `pip install --upgrade certifi` and re-run.

---

## Usage

### Mode A — Single URL

Crawl from one starting URL up to a given depth.

```bash
uv run python -m website_copier --url https://example.com
uv run python -m website_copier --url https://example.com --depth 2
uv run python -m website_copier --url https://example.com --depth 0   # page + its direct assets only
```

`--depth 0` fetches only the start page and all assets it directly references (CSS, JS, images) — no HTML link following.

### Mode B — Per-page depth (JSON)

Use a JSON file where each key is a start URL and the value is its individual crawl depth.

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

Pages on the same domain share a visited-URL set, so nothing is fetched twice.

### Mode C — TOML config file

Copy the example config and edit it:

```bash
cp config.example.toml config.toml
```

**`config.toml`:**
```toml
start_url = "https://example.com"
max_depth = 3
same_domain_only = true
proxy = ""                   # leave empty for no proxy

[cookies]
session_id = "abc123"
auth_token = "xyz789"
```

```bash
uv run python -m website_copier --config config.toml
```

For Mode B via config file, set `pages_file` instead of `start_url`:

```toml
pages_file = "pages.json"
same_domain_only = true
```

---

## All CLI Flags

| Flag | Description | Default |
|------|-------------|---------|
| `--url URL` | Start URL (Mode A) | — |
| `--pages FILE` | JSON file with `{url: depth}` (Mode B) | — |
| `--config FILE` | TOML config file (CLI flags override values from file) | — |
| `--depth N` | Max crawl depth for `--url` | `3` |
| `--proxy URL` | HTTP proxy (`http://user:pass@host:port`) | — |
| `--verbose`, `-v` | Enable debug-level logging | off |

CLI flags always override values from `--config`.

---

## Proxy and Authentication

### HTTP proxy

```bash
uv run python -m website_copier --url https://example.com \
    --proxy "http://login:password@192.168.1.1:8080"
```

Or in `config.toml`:
```toml
proxy = "http://login:password@192.168.1.1:8080"
```

### Cookie-based authentication

Cookies can only be set via the config file:

```toml
[cookies]
sessionid    = "abc123def456"
csrftoken    = "xyz"
remember_me  = "1"
```

```bash
uv run python -m website_copier --config config.toml --url https://mysite.com/dashboard
```

---

## Output Structure

All output goes to `parsed_sites/<domain>/` relative to the current working directory.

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

All internal URLs in the saved HTML and CSS files are rewritten to relative paths, so the site works correctly when opened from any subdirectory.

---

## Serving the Saved Site

```bash
# Python built-in server
cd parsed_sites/example.com
python -m http.server 8080

# Or with npx serve (requires Node.js)
npx serve parsed_sites/example.com

# Or with caddy
caddy file-server --root parsed_sites/example.com --listen :8080
```

---

## Development

```bash
# Install dev dependencies
uv sync

# Type checking
uv run mypy .
uv run pyright

# Run tests
uv run pytest
```

---

## Configuration Reference

### `config.toml` — Full Example

```toml
# ── Mode A: single start URL ──────────────────────────────
start_url = "https://example.com"
max_depth = 3

# ── Mode B: per-page depths (comment out start_url above) ─
# pages_file = "pages.json"

# ── General settings ──────────────────────────────────────
same_domain_only = true   # do not follow links to other domains
proxy = ""                # "http://user:pass@host:port" or leave empty

# ── Cookies (for authenticated sites) ────────────────────
[cookies]
# session_id = "abc123"
```

### `pages.json` — Full Example

```json
{
  "https://example.com/":         2,
  "https://example.com/blog":     3,
  "https://example.com/about":    1,
  "https://example.com/contact":  0
}
```

Depth `0` — fetch the page and its direct assets; do not follow any HTML links.

---

## Examples

```bash
# Shallow copy of a site (2 levels deep)
uv run python -m website_copier --url https://docs.example.com --depth 2

# Full crawl with proxy and cookies (via config)
uv run python -m website_copier --config config.toml

# Crawl specific sections at different depths
uv run python -m website_copier --pages pages.json --verbose

# Override depth from config at runtime
uv run python -m website_copier --config config.toml --depth 5

# Follow external links (cross-domain)
# Edit config.toml: same_domain_only = false
uv run python -m website_copier --config config.toml
```
