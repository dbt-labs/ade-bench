"""Run the generated equality macro against DuckDB, with dbt's context stubbed."""

from types import SimpleNamespace

import duckdb
import jinja2
import pytest

from ade_bench.utils.test_generator import get_equality_macro_content

ANSWER = "select * from (values (1, 'a'), (2, 'b'), (3, null)) as t(id, name)"


def passes(actual_sql, *answer_sqls):
    """True if the test returns no rows, which is how dbt marks a test as passed."""
    con = duckdb.connect()
    con.execute(f"create table model as {actual_sql}")
    answer_keys = [f"solution_{i}" for i in range(len(answer_sqls))]
    for key, sql in zip(answer_keys, answer_sqls):
        con.execute(f"create table {key} as {sql}")

    def get_columns(relation):
        names = [row[0] for row in con.execute(f"describe {relation}").fetchall()]
        return [SimpleNamespace(name=name, quoted=f'"{name}"') for name in names]

    env = jinja2.Environment(extensions=["jinja2.ext.do"])
    env.globals.update(
        execute=True,
        ref=lambda name: name,
        load_relation=lambda relation: relation,
        adapter=SimpleNamespace(get_columns_in_relation=get_columns),
        run_query=lambda sql: SimpleNamespace(rows=con.execute(sql).fetchall()),
    )
    macro = env.from_string(get_equality_macro_content()).module.ade_bench_equality_test
    return con.execute(macro("model", answer_keys)).fetchall() == []


def test_same_rows_in_another_order_pass():
    assert passes(f"{ANSWER} order by id desc", ANSWER)


@pytest.mark.parametrize(
    "actual",
    [
        pytest.param(f"{ANSWER} union all {ANSWER}", id="every-row-doubled"),
        pytest.param(f"{ANSWER} union all select 1, 'a'", id="one-row-repeated"),
        pytest.param(f"select * from ({ANSWER}) where id < 3", id="row-missing"),
        pytest.param(f"select id, 'x' as name from ({ANSWER})", id="wrong-values"),
    ],
)
def test_wrong_rows_fail(actual):
    assert not passes(actual, ANSWER)


def test_duplicates_the_answer_expects_pass():
    doubled = f"{ANSWER} union all {ANSWER}"
    assert passes(doubled, doubled)
    assert not passes(ANSWER, doubled)


def test_any_alternate_answer_can_match():
    assert passes(ANSWER, "select 9 as id, 'z' as name", ANSWER)
