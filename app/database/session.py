import os
from pathlib import Path
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

pool = ConnectionPool(os.environ["DATABASE_URL"], kwargs={"row_factory": dict_row}, open=False)

def init_db():
    pool.open()
    with pool.connection() as conn:  # commits on success, rolls back on error
        conn.execute((Path(__file__).parent.parent / "schema.sql").read_text())
