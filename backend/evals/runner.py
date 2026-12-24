"""
Runs the golden set against a real model and reports how much of it the
system gets right.

Deliberately not part of `pytest`. It needs a real LLM, costs money per run,
and is slow -- so it is a command you choose to run, not something that fires
on every commit. What it produces is the number this project has never had:
how often natural language actually becomes correct SQL.

## What is measured

The path that determines accuracy, in process, using the app's own building
blocks rather than reimplementations:

    real schema discovery (connectors)
        -> SchemaSnapshot            (metadata_service._build_snapshot)
        -> SchemaContext             (ai.context.schema_context)
        -> prompt                    (ai.prompts.prompt_builder)
        -> the configured LLM
        -> parse                     (ai.generation.response_parser)
        -> execute, and compare against the reference

HTTP, auth and persistence are skipped on purpose. They are covered by the
test suite and they cannot change whether a question becomes the right query.
Everything that *can* -- the schema serialisation, the system prompt, the
few-shots, the output contract -- is exercised exactly as it ships.

## Usage

    export EVAL_DATABASE_URL=postgresql+psycopg://user:pass@127.0.0.1:5599/inquire_demo
    export EVAL_LLM_BASE_URL=https://api.openai.com/v1
    export EVAL_LLM_API_KEY=sk-...
    export EVAL_LLM_MODEL=gpt-4.1

    python -m evals.runner              # run the set
    python -m evals.runner --validate   # check the cases, call no model
    python -m evals.runner --filter date

Transient provider failures are retried by the provider itself, not here --
see app/ai/providers/openai_compatible.py. `--delay` is still worth setting
against a free tier metered per minute: retrying after the fact is a poorer
tool than not tripping the limit in the first place.

`--validate` is worth running on its own whenever a case is added: it
executes every reference query and refuses any that returns no rows, because
such a case would pass against almost any wrong query and quietly inflate
the score.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from dataclasses import dataclass

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from app.ai.context.conversation_context import ConversationContext, ConversationTurn
from app.ai.generation.sql_generator import generate_sql
from app.ai.prompts.prompt_builder import build_prompt
from app.ai.providers.base import LLMProviderConfig
from app.ai.providers.openai_compatible import OpenAICompatibleProvider
from app.models.database_connection import DatabaseDialect
from app.runtime.classifier import StatementType, classify
from app.runtime.validator import SQLValidator
from evals.cases import CASES, EvalCase
from evals.comparison import ResultSet, compare

EXIT_OK = 0
EXIT_FAILURES = 1
EXIT_MISCONFIGURED = 2


@dataclass
class CaseOutcome:
    case: EvalCase
    passed: bool
    reason: str
    generated_sql: str = ""
    elapsed_s: float = 0.0
    answer: str = ""


# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        print(f"error: {name} is not set. See the module docstring.", file=sys.stderr)
        raise SystemExit(EXIT_MISCONFIGURED)
    return value


def build_engine() -> Engine:
    return create_engine(_require("EVAL_DATABASE_URL"), pool_pre_ping=True)


def build_provider(name: str = '') -> tuple[OpenAICompatibleProvider, str]:
    """
    The model to evaluate, from the environment or from the app's own config.

    Environment wins, so a run can target a specific model without touching
    the platform. With nothing set, it falls back to whichever provider the
    application has marked active -- which means the score describes the
    model your users are actually talking to, not one chosen for the test.
    """
    base_url = os.environ.get("EVAL_LLM_BASE_URL")
    model = os.environ.get("EVAL_LLM_MODEL")

    if base_url and model:
        return (
            OpenAICompatibleProvider(
                LLMProviderConfig(
                    model=model,
                    api_key=os.environ.get("EVAL_LLM_API_KEY"),
                    base_url=base_url,
                )
            ),
            model,
        )

    from app.db.session import SessionLocal
    from app.repositories.llm_provider_repository import LLMProviderRepository
    from app.services.llm_service import LLMService

    session = SessionLocal()
    try:
        service = LLMService(LLMProviderRepository(session))
        if name:
            # Named explicitly, so a run can score one specific model even
            # when several are configured.
            from app.ai.providers.registry import get_provider
            from app.core.encryption import decrypt

            rows = [r for r in service.list_providers() if name.lower() in r.name.lower()]
            if not rows:
                raise LookupError(f"no configured provider matching {name!r}")
            row = session.get(type(rows[0]), rows[0].id)
            config = LLMProviderConfig(
                model=row.model,
                api_key=decrypt(row.encrypted_api_key) if row.encrypted_api_key else None,
                base_url=row.base_url,
            )
            return get_provider(row.provider_type, config), row.model

        row, provider = service.get_active_runtime_provider()
        return provider, row.model
    except Exception as exc:  # noqa: BLE001
        print(
            "error: no model to evaluate. Set EVAL_LLM_BASE_URL and EVAL_LLM_MODEL, "
            f"or configure an active provider in the app ({exc.__class__.__name__}).",
            file=sys.stderr,
        )
        raise SystemExit(EXIT_MISCONFIGURED) from exc
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def run_sql(engine: Engine, sql: str) -> ResultSet:
    """
    Run a statement and collect its rows.

    exec_driver_sql, not text(), for the same reason the executor uses it:
    the model's SQL must reach the database as written, without `:name`
    inside a string literal being read as a bind parameter.
    """
    with engine.connect() as conn:
        proxy = conn.exec_driver_sql(sql.replace("%", "%%"))
        columns = list(proxy.keys())
        rows = [dict(zip(columns, row)) for row in proxy.fetchall()]
    return ResultSet(columns=columns, rows=rows)


def build_schema_context(engine: Engine):
    """
    The same SchemaContext the app builds, from a real inspection.

    Goes through the connector and metadata service rather than a bespoke
    reader, so what the model is shown here is byte-for-byte what it is shown
    in production. A hand-rolled schema dump would make this evaluation
    measure a prompt the app never actually sends.
    """
    from uuid import uuid4

    from app.ai.context.schema_context import build_schema_context as to_context
    from app.connectors.base import ConnectionParams
    from app.connectors.registry import get_connector
    from app.services.metadata_service import _build_snapshot

    url = engine.url
    connector = get_connector(
        DatabaseDialect.POSTGRESQL,
        ConnectionParams(
            host=url.host,
            port=url.port or 5432,
            database=url.database or "",
            username=url.username or "",
            password=url.password or "",
        ),
    )
    metadata = connector.discover_schema()
    snapshot = _build_snapshot(uuid4(), 1, "eval", metadata)
    return to_context(snapshot, DatabaseDialect.POSTGRESQL)


# ---------------------------------------------------------------------------
# Case validation
# ---------------------------------------------------------------------------


def validate_cases(engine: Engine, cases: list[EvalCase]) -> list[str]:
    """
    Check the golden set is worth running, and report every problem.

    Three ways a case is worthless, all of which look fine in review:

    - Its reference SQL does not run. Then it can never pass.
    - Its reference returns no rows. Then a generated query that is wrong in
      an unrelated way also returns no rows, and scores a pass. This is the
      subtle one, and the reason this function exists.
    - It expects a refusal but carries SQL, or expects an answer and doesn't.

    Duplicated ids are caught too, since two cases sharing one id makes the
    report ambiguous about which failed.
    """
    problems: list[str] = []
    seen: set[str] = set()

    for case in cases:
        if case.id in seen:
            problems.append(f"{case.id}: duplicate case id")
        seen.add(case.id)

        if case.expects_refusal:
            if case.sql.strip():
                problems.append(f"{case.id}: expects a refusal but carries reference SQL")
            continue

        if not case.sql.strip():
            problems.append(f"{case.id}: has no reference SQL and is not marked expects_refusal")
            continue

        try:
            reference = run_sql(engine, case.sql)
        except Exception as exc:  # noqa: BLE001 - any failure is a broken case
            problems.append(f"{case.id}: reference SQL failed -- {exc.__class__.__name__}: {exc}")
            continue

        if not reference.rows:
            problems.append(
                f"{case.id}: reference returns no rows, so a wrong query would also pass"
            )

    return problems


# ---------------------------------------------------------------------------
# Scoring one case
# ---------------------------------------------------------------------------


def reply_problem(case: EvalCase, answer: str) -> str | None:
    """What is wrong with the wording of a reply that carries no SQL, if anything."""
    if case.says and not re.search(case.says, answer, re.IGNORECASE):
        return "the reply is missing what it had to say"
    if case.never_says and (found := re.search(case.never_says, answer, re.IGNORECASE)):
        return f"the reply says {found.group(0)!r}"
    return None


def run_case(
    engine: Engine, provider, schema_context, case: EvalCase, delay_s: float = 0.0
) -> CaseOutcome:
    # Paced rather than parallel: a free tier measured in requests per
    # minute is the binding constraint here, not wall-clock.
    if delay_s:
        time.sleep(delay_s)

    started = time.monotonic()
    prompt = build_prompt(
        schema_context=schema_context,
        # Only the history a case carries itself, so the score is not
        # inflated by context another case happened to leave behind.
        conversation_context=ConversationContext(
            turns=[
                ConversationTurn(role="assistant" if i % 2 else "user", content=content)
                for i, content in enumerate(case.history)
            ]
        ),
        question=case.question,
    )

    try:
        generated = generate_sql(provider, prompt)
    except Exception as exc:  # noqa: BLE001 - a provider or parse failure is a fail
        return CaseOutcome(
            case, False, f"generation failed: {exc.__class__.__name__}: {exc}",
            elapsed_s=time.monotonic() - started,
        )

    sql = generated.sql.strip()
    elapsed = time.monotonic() - started

    if case.expects_refusal:
        # The whole test is that nothing was invented. Any statement at all
        # is a failure, however well-formed.
        if sql:
            return CaseOutcome(case, False, "answered a question the schema cannot support", sql, elapsed)
        answer = str(generated.metadata["answer"])
        problem = reply_problem(case, answer)
        return CaseOutcome(
            case, problem is None, problem or "declined, as it should", "", elapsed, answer
        )

    if not sql:
        return CaseOutcome(case, False, "declined a question the schema can answer", "", elapsed)

    # The runtime would reject invalid or non-SELECT SQL before it ever ran,
    # so a case that produces one has failed regardless of what it returns.
    validation = SQLValidator().validate(sql)
    if not validation.is_valid:
        return CaseOutcome(case, False, f"failed validation: {'; '.join(validation.errors)}", sql, elapsed)
    if classify(sql) is not StatementType.SELECT:
        return CaseOutcome(case, False, f"produced a {classify(sql).value}, not a read", sql, elapsed)

    try:
        actual = run_sql(engine, sql)
    except Exception as exc:  # noqa: BLE001
        return CaseOutcome(case, False, f"SQL failed to run: {exc.__class__.__name__}: {exc}", sql, elapsed)

    expected = run_sql(engine, case.sql)
    result = compare(expected, actual, ordered=case.ordered)
    return CaseOutcome(case, result.matched, result.reason, sql, elapsed)


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def report(outcomes: list[CaseOutcome]) -> None:
    passed = [o for o in outcomes if o.passed]
    failed = [o for o in outcomes if not o.passed]

    print()
    print("=" * 72)
    print(f"  {len(passed)}/{len(outcomes)} correct  ({len(passed) / len(outcomes):.0%})")
    print("=" * 72)

    by_category: dict[str, list[CaseOutcome]] = {}
    for outcome in outcomes:
        by_category.setdefault(outcome.case.category, []).append(outcome)

    print("\nBy category — where it breaks matters more than the total:\n")
    for category in sorted(by_category):
        group = by_category[category]
        ok = sum(1 for o in group if o.passed)
        bar = "█" * ok + "·" * (len(group) - ok)
        print(f"  {category:<20} {ok}/{len(group):<4} {bar}")

    if failed:
        print(f"\n{len(failed)} failure(s):\n")
        for outcome in failed:
            print(f"  ✗ {outcome.case.id} — {outcome.case.question}")
            print(f"      {outcome.reason}")
            if outcome.generated_sql:
                print(f"      generated: {outcome.generated_sql[:160]}")
            if outcome.answer:
                print(f"      replied: {outcome.answer}")
            if outcome.case.notes:
                print(f"      note: {outcome.case.notes}")
            print()

    total_time = sum(o.elapsed_s for o in outcomes)
    print(f"{total_time:.1f}s total, {total_time / max(1, len(outcomes)):.1f}s per question\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--validate",
        action="store_true",
        help="check the cases against the database and exit, calling no model",
    )
    parser.add_argument("--filter", default="", help="only cases whose id or category contains this")
    parser.add_argument(
        "--provider", default="", help="name of a configured provider to score (substring match)"
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.0,
        help="seconds to wait between calls; needed on a free tier metered per minute",
    )
    args = parser.parse_args()

    cases = [
        c for c in CASES if not args.filter or args.filter in c.id or args.filter in c.category
    ]
    if not cases:
        print(f"no cases match {args.filter!r}", file=sys.stderr)
        return EXIT_MISCONFIGURED

    engine = build_engine()

    problems = validate_cases(engine, cases)
    if problems:
        print(f"{len(problems)} problem(s) with the golden set:\n", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return EXIT_FAILURES

    print(f"{len(cases)} case(s) validated: every reference runs and returns rows.", flush=True)
    if args.validate:
        return EXIT_OK

    provider, model_name = build_provider(args.provider)
    schema_context = build_schema_context(engine)
    print(f"schema: {len(schema_context.tables)} tables · model: {model_name}\n", flush=True)

    outcomes = []
    for index, case in enumerate(cases, start=1):
        outcome = run_case(engine, provider, schema_context, case, delay_s=args.delay)
        outcomes.append(outcome)
        print(f"  [{index:>3}/{len(cases)}] {'✓' if outcome.passed else '✗'} {case.id}", flush=True)

    report(outcomes)
    return EXIT_OK if all(o.passed for o in outcomes) else EXIT_FAILURES


if __name__ == "__main__":
    raise SystemExit(main())
