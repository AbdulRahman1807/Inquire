# Inquire

NL2SQL Industrial Database Assistant — natural language querying with enforced, role-based database security.

See **[PROJECT.md](./PROJECT.md)** for what this project is, how the pipeline works, and the security model.

This is a two-app repo: a FastAPI backend (`backend/`) and a React + Vite frontend (`frontend/`).

---

## Prerequisites

- Python 3.11+
- Node.js 20+
- A PostgreSQL database for the platform's own metadata (users, roles, connections, conversations, audit logs). A free [Neon](https://neon.tech) instance or a local Postgres both work.
- An API key for at least one LLM provider (OpenAI, Anthropic, Google Gemini, Groq, or any OpenAI-compatible endpoint) — needed to use the chat feature, not to boot the app.

---

## Backend setup

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Create `backend/.env` from the template and fill it in:

```bash
cp .env.example .env
```

`backend/.env.example` documents every variable, but the ones you must set yourself:

- `DATABASE_URL` — your Postgres connection string, e.g. `postgresql+psycopg://user:password@host:5432/dbname`
- `JWT_SECRET` — generate with `python -c "import secrets; print(secrets.token_urlsafe(32))"`
- `ENCRYPTION_KEY` — generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` (encrypts stored database connection credentials at rest)

Optionally set `FIRST_SUPERUSER_EMAIL` / `FIRST_SUPERUSER_PASSWORD` / `FIRST_SUPERUSER_NAME` — on first startup, if no admin exists yet, one is created automatically from these. This only fires once; leave them blank to skip and promote a user to admin manually later.

Run migrations, then start the server:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

The API is now up at `http://localhost:8000`, with interactive docs at `http://localhost:8000/docs`.

### Connecting an LLM provider

LLM providers are not configured via environment variables — they're a platform resource, stored in the database and managed by an admin at runtime. Once logged in as an admin, call the API from `/docs` (there is no screen for this in the app yet):

```
POST /ai/providers
{
  "name": "my-provider",
  "provider_type": "openai_compatible",
  "base_url": "https://api.groq.com/openai/v1",
  "api_key": "<your key>",
  "model": "openai/gpt-oss-120b",
  "is_active": true
}
```

`provider_type` should be `"openai_compatible"` for anything speaking the OpenAI chat-completions format — this covers OpenAI itself, Groq, OpenRouter, self-hosted models (Ollama, vLLM, LM Studio), and Google Gemini via its OpenAI-compatible endpoint (`base_url: "https://generativelanguage.googleapis.com/v1beta/openai"`). Native Anthropic/Google provider types exist in the schema but are not yet implemented — use the OpenAI-compatible route for Gemini in the meantime.

---

## Frontend setup

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

`frontend/.env` only needs one variable, already correct by default:

```
VITE_API_BASE_URL=http://localhost:8000
```

The app is now up at `http://localhost:5173`.

---

## First login

1. Register a new account from the frontend's signup page, **or** log in with the `FIRST_SUPERUSER_*` credentials if you set them.
2. A freshly self-registered user gets the `member` role, which has no permissions — they can log in but see nothing yet. Log in as an admin and assign them a role (Users → Manage roles) such as `plant_floor_viewer` (read-only chat/query access) or `engineer` (read + write access).
3. Add a database connection under **Connections** (this is the database your team will actually query in natural language — separate from the platform's own Postgres metadata database).
4. Choose which tables each role may use: **Roles → Edit → Table access**. A role can use no tables until you pick some, and "All tables" also covers tables added later. Superusers are not limited. The model is only shown the tables the person asking may use. Picking single tables works on PostgreSQL and MySQL; on SQL Server and Oracle a role needs "All tables". Roles limited to single tables cannot change the database structure.
5. Open the **AI Workspace**, pick that connection, and start asking questions.

---

## Demo data

`backend/scripts/seed_demo_data.sql` loads a sample industrial-plant dataset (machines, operators, production orders, maintenance logs, quality inspections, sensor readings, inventory parts — ~450 rows total, fully cross-referenced) into a Postgres database, for demoing the chat feature without needing a real customer database.

```bash
createdb inquire_demo   # or use any existing throwaway Postgres database
psql "postgresql://user:password@host:5432/inquire_demo" -f backend/scripts/seed_demo_data.sql
```

Then add that database as a Connection in Inquire and try questions like:
- "Which machines are currently under maintenance?"
- "What's the defect rate by machine over the last 90 days?"
- "Show all failed quality inspections this month."
- "Which parts are below their reorder threshold?"
- "Who are the top 3 operators by units produced?"

Safe to re-run — the script drops and recreates all seven tables from scratch every time.

---

## Running the backend test suite

The tests run against a real Postgres instance (not SQLite/mocks) — they exercise the actual Alembic migration chain and a real target "customer" database. You need two throwaway Postgres databases available; by default the suite expects them at `127.0.0.1:5599` (override with the env vars below if yours live elsewhere):

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-dev.txt

export TEST_DATABASE_URL=postgresql+psycopg://testuser:testpass@127.0.0.1:5599/inquire_platform_test
export TEST_TARGET_DB_HOST=127.0.0.1
export TEST_TARGET_DB_PORT=5599
export TEST_TARGET_DB_NAME=inquire_customer_test
export TEST_TARGET_DB_USER=testuser
export TEST_TARGET_DB_PASSWORD=testpass

pytest
```

(`inquire_platform_test` is rebuilt from the real migration chain each run; `inquire_customer_test` is the scratch "customer" database the SQL-generation/execution tests run real queries against.)

### Frontend tests

```bash
cd frontend
npm install
npm test          # vitest run
```

Covers the chart-inference and axis maths in `src/features/visualization/` — the
logic that decides whether a result set can be charted and as what. It is tested
because it got that decision wrong twice in ways only a rendered chart revealed.

### Optional: MySQL verification tests

`backend/app/runtime/dialects` declares what each database can guarantee. For MySQL those declarations are checked against a real server by `tests/test_dialect_mysql.py`, which **skips** if no MySQL is reachable — Postgres is required to run the suite at all, MySQL is an extra. A skipped run leaves MySQL's capabilities unverified, and the skip message says so.

To enable them, provision a throwaway database and user (the password satisfies MySQL 8+'s default `validate_password` policy — mixed case, a digit and a symbol):

```sql
CREATE DATABASE IF NOT EXISTS inquire_mysql_test;
CREATE USER IF NOT EXISTS 'inquire_test'@'localhost' IDENTIFIED BY 'Inquire_Test1';
GRANT ALL PRIVILEGES ON inquire_mysql_test.* TO 'inquire_test'@'localhost';
FLUSH PRIVILEGES;
```

Defaults are `127.0.0.1:3306`, overridable with `TEST_MYSQL_HOST`, `TEST_MYSQL_PORT`, `TEST_MYSQL_NAME`, `TEST_MYSQL_USER`, `TEST_MYSQL_PASSWORD`.

---

## Supported databases

Support means a hand-written execution dialect whose capabilities have been checked against a real server — not "SQLAlchemy has a driver for it". Databases outside this list are refused rather than approximated, because a connection that succeeds reads as one this system stands behind.

| Database | Reads run in read-only mode | Bounds runaway reads | Bounds runaway **writes** | Previews a write before it runs | EXPLAIN | Verified against a real server |
|---|---|---|---|---|---|---|
| **PostgreSQL** | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ full suite |
| **MySQL / MariaDB** | ✅ | ✅ | ❌ | ✅ InnoDB only | ✅ | ✅ `tests/test_dialect_mysql.py` |
| **SQL Server** | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ code only |
| **Oracle** | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ code only |

The gaps are properties of the databases, not omissions:

- **MySQL gives no plan for a write.** SELECT and EXPLAIN both run in the database's own read-only mode. PostgreSQL still returns the plan of an `UPDATE` there without running it; MySQL refuses.
- **MySQL cannot bound a runaway write.** `max_execution_time` applies to read-only SELECTs; no session variable will stop a long-running `UPDATE`. Demonstrated by `test_a_slow_write_runs_past_its_timeout`.
- **MySQL previews InnoDB tables only.** Preview relies on a rollback undoing the statement. InnoDB does; MyISAM, MEMORY, ARCHIVE and CSV ignore transactions entirely, so a preview there would apply the change it was measuring. The storage engine of every table in the statement is checked before anything runs, and any uncertainty — including tables that couldn't be determined — blocks the preview. So does a trigger, which could write to a table the statement never names; MySQL only shows triggers to a login with the `TRIGGER` privilege. Losing the count never costs you the confirmation step.
- **SQL Server has no server-side statement timeout at all.** A client-side driver timeout stops this process waiting; the query keeps running on the server holding its locks.

Known gap, not a database limitation: **MariaDB's timeout path is written but untested.** MariaDB reports as dialect `mysql` yet spells the variable `max_statement_time`, in seconds rather than milliseconds; that branch exists and is unit-tested, but no real MariaDB has ever run this suite. Everything verified above was verified against MySQL.

Every connection reports these through `DialectCapabilities`, so nothing has to infer safety from a database's name.

**SQL Server** additionally needs the `pyodbc` package (commented out in `requirements.txt`) *and* Microsoft's ODBC driver, which is a system package — `brew tap microsoft/mssql-release && brew install msodbcsql18` on macOS. **Oracle** needs no host-level install: `oracledb` runs in thin mode.
