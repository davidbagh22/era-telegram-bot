import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


def _migration():
    path = Path(__file__).resolve().parents[1] / "alembic/versions/0079_drop_unused_tables.py"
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
