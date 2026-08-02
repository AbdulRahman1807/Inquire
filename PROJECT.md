# Inquire — NL2SQL Industrial Database Assistant

Inquire lets non-technical staff query and safely operate on a company's databases using plain English, while giving database administrators strict, role-based control over what actually gets executed.

It's built directly against the brief: *"Enable non-technical manufacturing and engineering staff to query complex databases using natural language while securing database write operations."*

---

## The problem it solves

Plant-floor and engineering staff need answers from company databases every day — "how many units failed QA this week," "which machines are due for maintenance" — but writing SQL isn't their job, and it shouldn't have to be. At the same time, letting anyone run arbitrary database queries is a real risk: a wrong `UPDATE` or `DELETE` can silently corrupt production data.

Inquire's answer: a conversational interface that turns natural language into SQL in real time, shows the generated query and its risk level before anything runs, requires explicit confirmation for anything that isn't a plain read, and enforces exactly what each person is allowed to do — at the database level, not just in the UI.

---

## How it works

```mermaid
flowchart LR
    A["Natural language question"] --> B["LLM (schema-aware)"]
    B --> C["Generated SQL + explanation"]
    C --> D["Validator\n(classify + block dangerous patterns)"]
    D --> E{"SELECT?"}
    E -- yes --> F["Execute immediately"]
    E -- no --> G["Confirmation required\n(checkbox or type CONFIRM)"]
    G --> H["Permission check\n(per statement type)"]
    H --> F
    F --> I["Results + audit log entry"]
```

1. **You ask a question in plain English**, scoped to a specific database connection.
2. **The LLM generates SQL** using the real, live schema of that connection (tables, columns, primary/foreign keys) — it never guesses at structure it hasn't been shown.
3. **Every generated statement is validated** before it's allowed anywhere near a real database: classified by type, checked for dangerous patterns (privilege escalation functions, multi-statement injection, DoS-prone calls), and rejected outright if it's not a real, parseable SQL statement.
4. **Read-only `SELECT` queries execute immediately.** Anything that writes or changes schema (`INSERT`/`UPDATE`/`DELETE`/DDL) stops and asks for explicit confirmation first — a checkbox for ordinary writes, and typing the word `CONFIRM` for schema-level changes, since those are often irreversible.
5. **Permission is checked again at confirm time**, per statement type, against the logged-in user's actual role — not just "can this person use the app," but "can *this specific person* run *this specific kind* of statement."
6. **Every step of the pipeline is written to an immutable audit log** — who asked what, what SQL was generated, whether it validated, whether it executed, and what happened.

---

## Role-based access, enforced for real

This is the part of the brief that's easy to fake with a UI toggle and easy to get wrong for real. Inquire enforces it at the same layer that actually runs SQL, independent of the frontend:

| Role | Can query (SELECT) | Can write (INSERT/UPDATE) | Can delete | Can change schema (DDL) | Sees admin pages (Users, Roles, Audit Logs, Dashboard) |
|---|---|---|---|---|---|
| **Plant Floor Viewer** | ✅ | ❌ | ❌ | ❌ | ❌ |
| **Engineer** | ✅ | ✅ | ❌ | ❌ | ❌ |
| **Admin** | ✅ | ✅ | ✅ | ✅ | ✅ |

A few things make this real rather than cosmetic:

- **Permissions are per SQL verb**, not one blanket "can execute" flag — a role can be granted `SELECT` without ever being able to escalate to `UPDATE`/`DELETE`/DDL, because those are separate, independently-granted permissions in the database.
- **The UI reflects this too**, not just the API — a Plant Floor Viewer's sidebar only shows the sections they can actually use; typing an admin URL directly shows a clean "access restricted" message instead of a broken page or leaked data.
- **DDL (schema changes) is its own, stricter permission**, on top of every other write permission — a role with full read/write/delete access still can't run `CREATE`/`ALTER`/`DROP`/`GRANT`/`REVOKE` unless explicitly granted that too. Today, only Admin has it.
- **Database connections are shared, admin-provisioned infrastructure** — an admin sets one up once, and every role with read access can query through it, exactly like a real organization's IT-managed database access.

---

## What's actually built (not a mock)

Every screen in the app is backed by a real API call against a real Postgres database (the platform's own metadata store) and real customer database connections — there is no mock or placeholder data left anywhere in the product.

**Conversational Query Interface** — chat-style, per-connection conversations, full history, real SQL generation via a live LLM provider (OpenAI, Anthropic, Google Gemini, or any self-hosted OpenAI-compatible model — Ollama, LM Studio, vLLM, Groq, OpenRouter, etc.).

**Secure SQL Translation Panel** — every generated query is shown with its explanation, statement type, and derived risk level before execution.

**Confirmation & Result Sandbox** — two-tier confirmation (checkbox for writes, typed confirmation for schema changes), real result tables with search/sort/CSV export.

**Schema-aware generation** — the model is given the connection's actual current schema (tables, columns, types, primary/foreign keys) on every request, refreshed on demand.

**Database connection management** — create, test, edit, and delete connections to Postgres, MySQL, or SQL Server databases, with encrypted credential storage.

**Full admin suite** — Dashboard (live connection/user/schema/audit counts), Users (role assignment), Roles (create custom roles with a permission checklist), Schema Explorer (browse live table structure per connection), Audit Logs (every pipeline event, immutable), Query History (real execution records, per connection).

**Session security** — 30-minute JWT expiry, enforced both server-side and client-side (an expired session is caught immediately, not just on next page refresh).

---

## Tech stack

**Backend:** FastAPI, SQLAlchemy, Alembic, PostgreSQL, JWT auth, Fernet-encrypted credential storage.
**Frontend:** React 19, TypeScript, Vite, Tailwind CSS, React Router.
**AI:** provider-agnostic LLM integration (OpenAI-compatible HTTP interface), schema-grounded prompt construction, structured SQL+explanation output parsing.
**Database support:** PostgreSQL, MySQL, SQL Server (via SQLAlchemy's dialect system — adding a new database is a small connector subclass, not a rewrite).

---

## Why this matters for the brief

- **Plant floor & engineering staff** get instant answers without ever touching SQL syntax.
- **Database administrators** get real, enforced control over who can write or delete data — not a UI suggestion, a database-level guarantee.
- **Every destructive action requires a deliberate, explicit human confirmation**, scaled to the actual severity of what's about to happen.
- **Nothing is a demo trick** — every table, every permission check, every audit entry reflects what the system actually did, because it's the same code path whether you're testing it or running it in production.
