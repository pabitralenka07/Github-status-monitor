# 🚦 GitHub Status Monitor

> 🛰️ A clean, responsive, security-hardened **Flask** dashboard that fetches and normalizes live service health from [githubstatus.com](https://www.githubstatus.com/) in real time.

---

## ✨ Features

- 📡 **Live Service Health** — Proxies GitHub's Statuspage API (`summary.json`) and normalizes overall status, components, and active incidents.
- 📊 **Severity-First Sorting** — Automatically surfaces non-operational services at the top (`Major Outage` → `Partial Outage` → `Degraded Performance` → `Under Maintenance`), followed alphabetically by operational services.
- 🚨 **Active Incident Tracking** — Displays active incidents with impact, status, and validated external `http`/`https` links.
- ⚡ **Thread-Safe TTL Caching** — Caches upstream responses in memory for `30s` (`CACHE_TTL_SECONDS`) to prevent hammering the upstream API on rapid refreshes.
- 🛡️ **Strict Security Headers & CSP** — Applies `Content-Security-Policy` (no inline scripts or styles), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: no-referrer` to every response.
- 📱 **Mobile-First Responsive UI** — Clean single-column mobile layout (`safe-area-inset-*` aware) scaling to a 2-column desktop grid where degraded/outage components span full width.
- ♿ **Accessible & Resilient** — Includes `aria-live="polite"` announcements, `prefers-reduced-motion` support, and a `Stale data` fallback indicator if a manual refresh fails after initial load.
- 🧪 **100% Test Coverage** — Offline unit and integration tests using `pytest`, `pytest-cov`, and `responses`, plus `ruff` linting.

---

## 🗂️ Project Structure

```text
.
├── app/
│   ├── __init__.py            # 🏭 Flask application factory & security headers hook
│   ├── config.py              # ⚙️ Upstream URL, timeouts, severity specs & CSP headers
│   ├── routes.py              # 🛣️ Blueprint routes (/, /api/status) & StatusCache
│   ├── status_client.py       # 🔌 Pure-Python Statuspage client & payload normalizer
│   ├── static/
│   │   ├── css/styles.css     # 🎨 Responsive, accessible styling
│   │   └── js/app.js          # ⚡ Fetch controller & XSS-safe DOM rendering
│   └── templates/
│       └── index.html         # 📄 CSP-clean single-page template
├── tests/
│   ├── fixtures/
│   │   └── summary_sample.json
│   ├── test_routes.py         # 🧪 Route, cache, error-mapping & header tests
│   └── test_status_client.py  # 🧪 Offline client & normalization tests
├── pyproject.toml             # 📦 Project, pytest, ruff & coverage configuration
├── requirements.txt           # 📋 Runtime & development dependencies
├── index.html                 # 🌐 Static entry point for GitHub Pages (upstream CORS mode)
└── .nojekyll                  # 📄 Disables Jekyll processing on GitHub Pages
```

---

## ⚙️ Tech Stack

| Layer | Technology |
| :--- | :--- |
| 🐍 **Backend** | Python `>=3.11`, Flask `3.1.3`, Requests `2.34.2` |
| 🎨 **Frontend** | Vanilla HTML5, CSS3, ES6+ JavaScript (zero build step) |
| 🧪 **Testing & QA** | Pytest `9.2.0`, pytest-cov `7.1.0`, Responses `0.26.3`, Ruff `0.17.7` |

---

## 🚀 Getting Started

### 1️⃣ Clone the repository

```zsh
git clone https://github.com/pabitralenka07/Github-status-monitor.git
cd Github-status-monitor
```

### 2️⃣ Create a virtual environment & install dependencies

```zsh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3️⃣ Run the Flask server

```zsh
flask --app app run --port 5001
```

> 💡 Use `--debug` during local development for auto-reload. Port `5001` avoids macOS AirPlay Receiver on port `5000`.

Open in your browser:
- 🌐 **Dashboard:** `http://127.0.0.1:5001/`
- 🔌 **JSON API:** `http://127.0.0.1:5001/api/status`

---

## 🔌 API Reference

### `GET /api/status`

Returns the normalized GitHub status report along with cache metadata.

#### ✅ `200 OK` Example Response

```json
{
  "fetched_at": "2026-12-15T15:00:00Z",
  "upstream_updated_at": "2026-12-15T14:33:07.499Z",
  "overall": {
    "indicator": "none",
    "description": "All Systems Operational"
  },
  "components": [
    {
      "id": "8l4ygp009s5s",
      "name": "Git Operations",
      "status": "operational",
      "label": "Operational",
      "severity": 0,
      "updated_at": "2026-11-25T16:25:34.166Z",
      "description": "Performance of git clones, pulls, pushes, and associated operations"
    }
  ],
  "incidents": [],
  "cached": false,
  "cache_age_seconds": 0.0
}
```

#### ❌ Error Responses

| Status | Error | Description |
| :--- | :--- | :--- |
| `502 Bad Gateway` | `Upstream error` | Upstream returned a non-200 response, invalid JSON, or a network error occurred |
| `504 Gateway Timeout` | `Upstream timeout` | Upstream did not respond within the `(5.0s, 5.0s)` connect/read timeout window |

---

## 🎯 Component Severity Mapping

| Status | Label | Severity |
| :--- | :--- | :---: |
| `major_outage` | 🔴 Major Outage | `4` |
| `partial_outage` | 🟠 Partial Outage | `3` |
| `degraded_performance` | 🟡 Degraded Performance | `2` |
| `unknown` *(fallback)* | ❓ Unknown | `2` |
| `under_maintenance` | 🔵 Under Maintenance | `1` |
| `operational` | 🟢 Operational | `0` |

---

## 🧪 Testing & Linting

All tests run 100% offline using mocked HTTP responses:

```zsh
# 🧪 Run tests with branch coverage
pytest --cov=app --cov-report=term-missing

# 🧹 Run linter
ruff check .
```

---

## 🔒 Security Highlights

- 🚫 **Zero inline scripts or styles** — enforced via `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; ...`
- 🧱 **Clickjacking & MIME-sniffing protection** — `X-Frame-Options: DENY` and `X-Content-Type-Options: nosniff`
- 🔗 **Safe external links** — incident URLs are parsed and filtered to `http:` / `https:` schemes with `rel="noopener noreferrer"`
- 🕵️ **Safe error handling** — internal tracebacks are logged server-side and never exposed in API responses
