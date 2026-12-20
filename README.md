# Campus Break (Swiggy Clone)

A student break-slot food ordering and timetable management web application built with Python (`http.server.ThreadingHTTPServer`), TiDB Cloud (MySQL-compatible), and vanilla HTML/CSS/JavaScript.

## Project Structure

```text
.
├── app.py                  # HTTP server, static file serving, and REST API endpoints
├── campus_break.py         # Business logic (auth, orders, slots, timetable CRUD)
├── db.py                   # TiDB Cloud / MySQL connection (with TLS/SSL) and helpers
├── setup_db.py             # Idempotent schema creation and sample data seeding
├── schema.sql              # MySQL table definitions
├── timetable_parser.py     # PDF/image timetable parsing and break-slot detection
├── requirements.txt        # Python dependencies
├── .env.example            # Environment variable template
├── .gitignore              # Git exclusions
└── static/
    ├── index.html          # Frontend UI
    ├── styles.css          # Stylesheet
    └── app.js              # Frontend state, API calls, and hash router
```

## Local Setup

1. **Create and activate a virtual environment**
   ```bash
   python -m venv .venv
   # Windows (PowerShell):
   .venv\Scripts\Activate.ps1
   # macOS/Linux:
   source .venv/bin/activate
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables**
   Copy `.env.example` to `.env` and fill in your TiDB Cloud (or local MySQL) credentials:
   ```bash
   cp .env.example .env
   ```

4. **Run the application**
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:8000` (or `http://localhost:8000`) in your browser.

---

## Cloud Deployment (Render + TiDB Cloud)

### 1. Required Environment Variables on Render
Add the following environment variables in your Render Web Service (**Environment** tab) using the connection details from your TiDB Cloud cluster (**Connect** dialog):

| Variable | Description | Example |
| --- | --- | --- |
| `DB_HOST` | TiDB Cloud host | `gateway01.us-east-1.prod.aws.tidbcloud.com` |
| `DB_PORT` | TiDB Cloud port | `4000` |
| `DB_USER` | TiDB Cloud username (includes cluster prefix) | `2abcXYZ.root` |
| `DB_PASSWORD` | TiDB Cloud password | `(secret)` |
| `DB_NAME` | Target database name | `swiggy` |
| `DB_SSL_CA` | *(Optional)* Custom CA cert path (defaults to `certifi` bundle for remote hosts) | `/etc/secrets/ca.pem` |

> Note: Render automatically injects `PORT` at runtime; `app.py` binds to `0.0.0.0:$PORT`. Remote hosts automatically use TLS/SSL with CA verification via `certifi`.

### 2. Render Service Configuration
1. Push this repository to GitHub (`.env` is excluded by `.gitignore`).
2. In the [Render Dashboard](https://dashboard.render.com/), click **New +** → **Web Service**.
3. Connect your GitHub repository (`NishaTyson/swiggyy`).
4. Configure the service:
   - **Runtime**: `Python 3`
   - **Build Command**:
     ```bash
     pip install -r requirements.txt
     ```
   - **Start Command**:
     ```bash
     python app.py
     ```
   - **Health Check Path**: `/health`
5. Add the environment variables listed above and click **Create Web Service**.
