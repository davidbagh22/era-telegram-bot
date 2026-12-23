import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


def _migration(name="0079_drop_unused_tables"):
    path = Path(__file__).resolve().parents[1] / f"alembic/versions/{name}.py"
    spec = importlib.util.spec_from_file_location("drop_unused_tables", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_only_empty_unused_tables_are_dropped_and_downgrade_restores_them():
    module = _migration()
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE partners (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE feedback (id INTEGER PRIMARY KEY)"))
        with Operations.context(MigrationContext.configure(conn)):
            module.downgrade()
            conn.execute(
                text(
                    "INSERT INTO recommendations (semantic_tag, family, title, experiment, active) "
                    "VALUES ('t', 'f', 'title', 'e', 1)"
                )
            )
            module.upgrade()
            module.upgrade()
            # The table holding a row survives; unrelated empty tables are untouched.
            assert set(inspect(conn).get_table_names()) == {"partners", "feedback", "recommendations"}
            assert conn.scalar(text("SELECT count(*) FROM recommendations")) == 1

            conn.execute(text("DELETE FROM recommendations"))
            module.upgrade()
            assert set(inspect(conn).get_table_names()) == {"partners", "feedback"}

            module.downgrade()
            assert set(module.UNUSED_TABLES) <= set(inspect(conn).get_table_names())


def test_recurring_templates_table_is_dropped_only_when_empty():
    module = _migration("0080_drop_recurring_templates")
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE offices (id INTEGER PRIMARY KEY)"))
        with Operations.context(MigrationContext.configure(conn)):
            module.downgrade()
            conn.execute(text(f"INSERT INTO {module.TABLE} (title) VALUES ('t')"))
            module.upgrade()
            assert conn.scalar(text(f"SELECT count(*) FROM {module.TABLE}")) == 1

            conn.execute(text(f"DELETE FROM {module.TABLE}"))
            module.upgrade()
            module.upgrade()
            assert inspect(conn).get_table_names() == ["offices"]
