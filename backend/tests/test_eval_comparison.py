"""
Tests for the evaluation's scoring rule.

The comparator decides every pass and fail in the accuracy suite, so a bug
here produces a number that looks like a measurement and isn't -- which is
worse than having no number, because people act on it. These run in the
normal test suite even though the evaluation itself does not.

The cases below are split between what must be *forgiven* (a correct answer
written differently) and what must be *caught* (a wrong answer that
superficially resembles a right one). The second half matters more: a
comparator that is too generous silently inflates the score.
"""

from decimal import Decimal
from datetime import date, datetime

from evals.comparison import ResultSet, compare


def rs(columns: list[str], *rows: tuple) -> ResultSet:
    return ResultSet(columns=columns, rows=[dict(zip(columns, row)) for row in rows])


class TestForgivesDifferentWaysOfBeingRight:
    def test_column_names_do_not_have_to_match(self):
        # `SELECT COUNT(*) AS total` and `... AS n` are the same answer.
        expected = rs(["total"], (42,))
        actual = rs(["n"], (42,))
        assert compare(expected, actual).matched

    def test_row_order_is_ignored_unless_the_question_asked_for_one(self):
        expected = rs(["name"], ("a",), ("b",))
        actual = rs(["name"], ("b",), ("a",))
        assert compare(expected, actual).matched

    def test_decimal_int_and_float_are_one_number(self):
        expected = rs(["v"], (Decimal("12.50"),))
        actual = rs(["v"], (12.5,))
        assert compare(expected, actual).matched

    def test_a_date_and_a_midnight_datetime_agree(self):
        expected = rs(["d"], (date(2026, 7, 1),))
        actual = rs(["d"], (datetime(2026, 7, 1, 0, 0),))
        assert compare(expected, actual).matched

    def test_floating_point_drift_is_absorbed(self):
        # Different summation order, same total.
        expected = rs(["v"], (0.1 + 0.2,))
        actual = rs(["v"], (0.3,))
        assert compare(expected, actual).matched

    def test_nulls_compare_equal_to_nulls(self):
        expected = rs(["a", "b"], (1, None))
        actual = rs(["x", "y"], (1, None))
        assert compare(expected, actual).matched

    def test_select_star_passes_a_reference_that_named_two_columns(self):
        """
        The loosening the first real run argued for. Nine of its failures
        were this exact shape: the model answered with `SELECT *`, which is
        arguably the better answer for a person, and scored a fail purely
        because the reference happened to project two columns.
        """
        expected = rs(["part_name", "quantity_on_hand"], ("bearing", 3), ("seal", 7))
        actual = rs(
            ["id", "part_number", "part_name", "category", "quantity_on_hand"],
            (1, "P-1", "bearing", "spares", 3),
            (2, "P-2", "seal", "spares", 7),
        )
        result = compare(expected, actual)
        assert result.matched
        assert "found among 5 returned" in result.reason

    def test_extra_columns_are_forgiven_under_an_order_too(self):
        expected = rs(["v"], (3,), (2,), (1,))
        actual = rs(["name", "v"], ("c", 3), ("b", 2), ("a", 1))
        assert compare(expected, actual, ordered=True).matched

    def test_mixed_nulls_and_numbers_sort_without_blowing_up(self):
        # Python refuses to order None against a float; the comparator must
        # still be able to put unordered rows into a stable sequence.
        expected = rs(["v"], (1.0,), (None,), (2.0,))
        actual = rs(["v"], (None,), (2.0,), (1.0,))
        assert compare(expected, actual).matched


class TestCatchesWrongAnswers:
    def test_a_different_number_fails(self):
        assert not compare(rs(["v"], (42,)), rs(["v"], (43,))).matched

    def test_missing_rows_fail(self):
        expected = rs(["v"], (1,), (2,), (3,))
        actual = rs(["v"], (1,), (2,))
        result = compare(expected, actual)
        assert not result.matched
        assert "3 row(s), got 2" in result.reason

    def test_missing_columns_fail(self):
        expected = rs(["a", "b"], (1, 2))
        actual = rs(["a"], (1,))
        result = compare(expected, actual)
        assert not result.matched
        assert "at least 2 column(s)" in result.reason

    def test_extra_columns_carrying_the_wrong_values_still_fail(self):
        # Forgiving extras must not become forgiving everything: none of the
        # returned columns holds the reference's value.
        expected = rs(["total"], (42,))
        actual = rs(["a", "b", "c"], (1, 2, 3))
        assert not compare(expected, actual).matched

    def test_row_order_is_enforced_when_the_question_implies_one(self):
        # "The three largest" in the wrong order is not a top 3.
        expected = rs(["v"], (3,), (2,), (1,))
        actual = rs(["v"], (1,), (2,), (3,))
        assert compare(expected, actual, ordered=True).matched is False
        # …and the same data passes when order was never asked for.
        assert compare(expected, actual, ordered=False).matched

    def test_true_does_not_equal_one(self):
        # bool is an int in Python. Without a guard, a query returning a
        # flag would score equal to one returning a count of 1.
        assert not compare(rs(["v"], (True,)), rs(["v"], (1,))).matched

    def test_a_difference_beyond_tolerance_fails(self):
        assert not compare(rs(["v"], (1.0,)), rs(["v"], (1.001,))).matched

    def test_swapped_column_order_fails(self):
        # Deliberate: the comparator has no way to tell a deliberate column
        # order from an accidental one, so it holds the reference's.
        expected = rs(["a", "b"], (1, 2))
        actual = rs(["a", "b"], (2, 1))
        assert not compare(expected, actual).matched

    def test_the_reason_explains_the_failure(self):
        result = compare(rs(["v"], (1,)), rs(["v"], (2,)))
        assert "row 0 differs" in result.reason


class TestEmptyResults:
    def test_two_empty_results_match(self):
        # True, and exactly why runner.validate_cases refuses to let a case
        # whose reference returns nothing into the set: it would pass
        # against almost any wrong query.
        assert compare(rs(["v"]), rs(["v"])).matched

    def test_empty_does_not_match_non_empty(self):
        assert not compare(rs(["v"]), rs(["v"], (1,))).matched
