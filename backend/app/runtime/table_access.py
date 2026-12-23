"""
app/runtime/table_access.py

Works out which tables a statement touches, so access to them can be checked.

The rule throughout: anything not understood is refused. A wrong refusal is an
inconvenience; a missed table shows someone data they may not see. So
functions are allowed by name rather than blocked by name (query_to_xml and
friends take a query as text, and the parser cannot see inside it), and text
that a parser and a database could read differently is refused before parsing.

What this cannot see is what the database's owner attached to a table that was
granted: a view's own tables, a trigger, or a function written to take that
table's rows. Granting the table grants those too.

Only PostgreSQL and MySQL are covered. On other databases a statement can only
be run by someone with access to every table, which needs no analysis.

This module knows nothing about users or grants -- see
app/services/table_access_service.py.
"""

import re
import string
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.dialects.mysql import MySQL
from sqlglot.dialects.postgres import Postgres

from app.models.database_connection import DatabaseDialect


class UncheckableSQLError(Exception):
    """The tables a statement touches could not be established for certain."""


@dataclass(frozen=True)
class TableRef:
    """A table as named in a statement. ``schema`` is None if it was not given."""

    schema: str | None
    name: str

    def __str__(self) -> str:
        return f"{self.schema}.{self.name}" if self.schema else self.name


# sqlglot folds several functions into one node (NVL and COALESCE are both
# Coalesce), and the database runs the name as written. This setting keeps it.
_NAME = "written_name"


class _Postgres(Postgres):
    ORIGINAL_NAME_META_KEY = _NAME


class _MySQL(MySQL):
    ORIGINAL_NAME_META_KEY = _NAME


_DIALECTS = {DatabaseDialect.POSTGRESQL: _Postgres, DatabaseDialect.MYSQL: _MySQL}

_ALLOWED_ROOTS = (exp.Query, exp.Values, exp.Insert, exp.Update, exp.Delete, exp.Merge)

# Text where the parser and the database can disagree about what is code.
_AMBIGUOUS_TEXT: tuple[tuple[re.Pattern, str], ...] = (
    # MySQL runs the contents of /*! ... */, and only PostgreSQL nests them.
    (re.compile(r"/\*"), "a block comment"),
    # MySQL reads "--" as a comment only when a space follows.
    (re.compile(r"--(?![ \t\r\n]|\Z)"), "a comment with no space after --"),
    # Whether \' ends a string depends on server settings.
    (re.compile(r"""\\['"]"""), "a backslash before a quote"),
)

_FOLD = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)

# Functions that only work on the values they are given. Never add one that
# takes a query or a table name as text, or that reads files or settings.
_ALLOWED_FUNCTIONS = frozenset(
    """
    count sum avg min max array_agg string_agg group_concat any_value bool_and bool_or every
    bit_and bit_or stddev stddev_pop stddev_samp std variance var_pop var_samp corr covar_pop
    covar_samp regr_slope regr_intercept regr_r2 percentile_cont percentile_disc mode grouping
    row_number rank dense_rank percent_rank cume_dist ntile lag lead first_value last_value
    nth_value
    coalesce nullif ifnull isnull if greatest least
    abs ceil ceiling floor round trunc truncate mod div power pow sqrt cbrt exp ln log log10 log2
    sign pi degrees radians sin cos tan asin acos atan atan2 random rand width_bucket
    length char_length character_length octet_length bit_length lower upper lcase ucase initcap
    trim ltrim rtrim btrim lpad rpad left right substr substring mid substring_index split_part
    replace translate reverse repeat concat concat_ws strpos position instr locate starts_with
    ascii chr char format field elt find_in_set strcmp hex md5 quote_literal
    regexp_replace regexp_match regexp_matches regexp_like regexp_count regexp_substr regexp_instr
    regexp_split_to_array regexp_split_to_table to_char to_number cast convert
    now current_date current_time current_timestamp localtime localtimestamp curdate curtime
    transaction_timestamp statement_timestamp clock_timestamp sysdate utc_date utc_time
    utc_timestamp date time timestamp year quarter month week day hour minute second dayofweek
    dayofmonth dayofyear dayname monthname weekday weekofyear yearweek last_day extract
    date_part date_trunc date_bin age date_add date_sub adddate subdate addtime subtime datediff
    timediff timestampdiff timestampadd date_format time_format str_to_date time_to_sec
    sec_to_time unix_timestamp from_unixtime to_days from_days makedate maketime to_date
    to_timestamp make_date make_time make_timestamp make_interval justify_days justify_hours
    justify_interval isfinite
    json_extract json_unquote json_value json_contains json_length json_keys json_object
    json_array json_arrayagg json_objectagg json_agg jsonb_agg json_object_agg jsonb_object_agg
    json_build_object jsonb_build_object json_build_array jsonb_build_array json_extract_path
    json_extract_path_text jsonb_extract_path jsonb_extract_path_text json_array_length
    jsonb_array_length json_array_elements json_array_elements_text jsonb_array_elements
    jsonb_array_elements_text json_each json_each_text jsonb_each jsonb_each_text
    json_object_keys jsonb_object_keys json_typeof jsonb_typeof to_json to_jsonb row_to_json
    unnest array_length cardinality array_to_string string_to_array array_position array_append
    array_remove array_cat generate_series
    """.split()
)

# Function nodes that carry no written name because they come from fixed
# syntax (CAST(x AS y), EXTRACT(x FROM y), CASE, AND, EXISTS ...), not from a
# name the author chose.
_ALLOWED_SYNTAX = frozenset(
    """
    And Or Xor Case If Exists Cast TryCast Extract Trim Substring StrPosition Overlay GroupConcat
    CurrentDate CurrentTime CurrentTimestamp Localtime Localtimestamp Array Chr Ceil Floor
    JSONExtract JSONExtractScalar JSONBExtract JSONBExtractScalar RegexpLike RegexpILike
    TsOrDsToDate TsOrDsToTimestamp Unnest
    """.split()
)


def supports(dialect: DatabaseDialect) -> bool:
    """Whether statements for *dialect* can be analysed at all."""
    return dialect in _DIALECTS


def tables_touched(sql: str, dialect: DatabaseDialect) -> set[TableRef]:
    """
    Every real table *sql* reads or writes, at any depth.

    Raises UncheckableSQLError, with a reason fit to show the user, whenever
    that cannot be established for certain.
    """
    if not supports(dialect):
        raise UncheckableSQLError(f"table checks are not available for {dialect.value}")

    for pattern, what in _AMBIGUOUS_TEXT:
        if pattern.search(sql):
            raise UncheckableSQLError(f"it contains {what}")

    try:
        statements = [s for s in sqlglot.parse(sql, dialect=_DIALECTS[dialect]) if s is not None]
    except Exception as exc:  # noqa: BLE001 - any failure to parse is a refusal
        raise UncheckableSQLError("it could not be read reliably") from exc

    if len(statements) != 1 or not isinstance(statements[0], _ALLOWED_ROOTS):
        raise UncheckableSQLError("it is not a single read, insert, update or delete")

    function_sources = _function_sources(statements[0], dialect)
    found: set[TableRef] = set()
    for node in statements[0].walk():
        if isinstance(node, (exp.Command, exp.Into)):
            raise UncheckableSQLError("it could not be read reliably")
        _check_function(node)
        _check_attribute(node, function_sources, dialect)
        if isinstance(node, exp.Table):
            ref = _table_ref(node, dialect)
            if ref is not None:
                found.add(ref)
    return found


def _check_function(node: exp.Expression) -> None:
    written = node.meta.get(_NAME)
    if written is None and isinstance(node, exp.Anonymous):
        written = node.name
        # schema.function(): the schema decides what runs, not the name.
        if isinstance(node.parent, exp.Dot):
            raise UncheckableSQLError(f"it uses the function {written}")

    if written is not None:
        if written.translate(_FOLD) not in _ALLOWED_FUNCTIONS:
            raise UncheckableSQLError(f"it uses the function {written}")
    elif isinstance(node, exp.Func) and type(node).__name__ not in _ALLOWED_SYNTAX:
        raise UncheckableSQLError(f"it uses {node.sql_name()}")


def _function_sources(
    statement: exp.Expression, dialect: DatabaseDialect
) -> dict[str, set[str]]:
    """
    Functions used as tables: the name each goes by, and the columns it is
    known to have. For _check_attribute.
    """
    sources: dict[str, set[str]] = {}
    for node in statement.walk():
        if isinstance(node, exp.Unnest):
            function = node
        elif isinstance(node, (exp.Table, exp.Lateral)) and isinstance(node.this, exp.Func):
            function = node.this
        else:
            continue

        written = function.meta.get(_NAME)
        if isinstance(function, exp.Unnest):
            written = "unnest"
        elif isinstance(function, exp.Anonymous):
            written = function.name

        alias = node.args.get("alias")
        if alias is not None and alias.this is not None:
            name = _identifier(alias.this, dialect)
        elif written is not None:
            name = written.translate(_FOLD)
        else:
            raise UncheckableSQLError("it uses a function as a table without naming it")

        declared = alias.args.get("columns") if alias is not None else None
        if declared:
            columns = {
                _identifier(c if isinstance(c, exp.Identifier) else c.this, dialect)
                for c in declared
            }
        else:
            columns = {"key", "value", "ordinality"}
            # Their one column takes the source's own name. Not true of
            # functions that name their output, such as json_each.
            if written is not None and written.translate(_FOLD) in ("generate_series", "unnest"):
                columns.add(name)
        sources[name] = sources[name] & columns if name in sources else columns
    return sources


def _check_attribute(
    node: exp.Expression, function_sources: dict[str, set[str]], dialect: DatabaseDialect
) -> None:
    """
    Refuse ``x.f`` where PostgreSQL could read it as the function call f(x).

    It does so when x is a plain value. ``('SELECT ...'::text).ts_stat`` runs
    the text, and so does ``q.ts_stat`` when q is a function used as a table.
    On an ordinary table or subquery it is a column.
    """
    if isinstance(node, exp.Dot):
        raise UncheckableSQLError("it reads a field of a value")
    if not isinstance(node, exp.Column) or node.args.get("table") is None:
        return
    columns = function_sources.get(_identifier(node.args["table"], dialect))
    if columns is None or isinstance(node.this, exp.Star):
        return
    if _identifier(node.this, dialect) not in columns:
        raise UncheckableSQLError(f"it reads {node.name} from a function's result")


def _table_ref(table: exp.Table, dialect: DatabaseDialect) -> TableRef | None:
    """The real table *table* names, or None if it names something else."""
    if isinstance(table.this, exp.Func) and not table.db:
        return None  # A function used as a table; _check_function decides.
    if not isinstance(table.this, exp.Identifier) or table.catalog:
        raise UncheckableSQLError("it names a table in a way that could not be read")

    # MySQL's DELETE a, b FROM ...: these repeat names from the FROM clause,
    # which is checked in its own right, and may be aliases.
    if table.arg_key == "tables" and isinstance(table.parent, exp.Delete):
        return None

    name = _identifier(table.this, dialect)
    if table.db:
        return TableRef(_identifier(table.args["db"], dialect), name)
    if _is_cte(table, name, dialect):
        return None
    return TableRef(None, name)


def _identifier(node: exp.Identifier, dialect: DatabaseDialect) -> str:
    # PostgreSQL lowercases unquoted names. MySQL's rule depends on the
    # server, so its names must match exactly.
    if dialect is DatabaseDialect.POSTGRESQL and not node.args.get("quoted"):
        return node.name.translate(_FOLD)
    return node.name


def _is_cte(table: exp.Table, name: str, dialect: DatabaseDialect) -> bool:
    """
    Whether *name* refers to a WITH query visible from where *table* stands.

    Sharing a name with a WITH query is not enough: in
    ``WITH s AS (SELECT * FROM s) ...`` the inner ``s`` is the real table.
    """
    # The target of a write is always a real table.
    if table.arg_key == "this" and isinstance(
        table.parent, (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Schema)
    ):
        return False

    child, node = table, table.parent
    while node is not None:
        if isinstance(node, exp.With):
            # Inside one of the queries: only the ones before it are visible,
            # and itself if RECURSIVE.
            visible = node.expressions[: child.index + (1 if node.recursive else 0)]
        else:
            with_ = node.args.get("with_")
            visible = with_.expressions if with_ is not None and with_ is not child else []
        if any(_identifier(cte.args["alias"].this, dialect) == name for cte in visible):
            return True
        child, node = node, node.parent
    return False
