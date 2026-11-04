import threading
from pathlib import Path

import duckdb
import polars as pl

from backend import config
from backend.engine.registry import ALLOWED_TABLES, DIM_SOURCES

WAREHOUSE = config.STORAGE_DIR / "warehouse.duckdb"


def build_warehouse(data_dir: Path = config.DATA_DIR, target: Path = WAREHOUSE) -> Path:
    if target.exists():
        target.unlink()
    con = duckdb.connect(str(target))
    for table in ALLOWED_TABLES:
        csv = (data_dir / f"{table}.csv").as_posix()
        con.execute(
            f"CREATE TABLE {table} AS SELECT * FROM "
            f"read_csv('{csv}', header=true, nullstr='\\N', sample_size=-1)"
        )
    con.close()
    return target


class QueryTimeout(Exception):
    pass


class DataSource:
    dialect = "duckdb"

    def __init__(self, path: Path = WAREHOUSE):
        if not Path(path).exists():
            build_warehouse(target=Path(path))
        self.path = Path(path)
        self.con = duckdb.connect(str(self.path), read_only=True)
        try:
            self.con.execute("PRAGMA memory_limit='256MB'")
            self.con.execute("PRAGMA threads=2")
        except Exception:
            pass
        self._lock = threading.Lock()
        self._dicts: dict[str, list[str]] = {}

    def query(self, sql: str, params: list | None = None, timeout: float = config.DB_TIMEOUT_SEC) -> pl.DataFrame:
        timed_out = False

        def on_timeout():
            nonlocal timed_out
            timed_out = True
            self.con.interrupt()

        timer = threading.Timer(timeout, on_timeout)
        timer.start()
        try:
            with self._lock:
                return pl.from_arrow(self.con.sql(sql, params=params or None).to_arrow_table())
        except duckdb.InterruptException:
            raise QueryTimeout(f"ERR_TIMEOUT_EXCEEDED: запрос к БД прерван через {timeout} c")
        except Exception:
            if timed_out:
                raise QueryTimeout(f"ERR_TIMEOUT_EXCEEDED: запрос к БД прерван через {timeout} c")
            raise
        finally:
            timer.cancel()

    def values(self, dim: str) -> list[str]:
        if dim not in self._dicts:
            table, col = DIM_SOURCES[dim]
            df = self.query(f"SELECT DISTINCT {col} AS v FROM {table} WHERE {col} IS NOT NULL ORDER BY 1")
            self._dicts[dim] = df["v"].to_list()
        return self._dicts[dim]

    def max_fact_month(self):
        return self.query("SELECT CAST(date_trunc('month', max(sale_date)) AS DATE) AS m FROM sales")["m"][0]

    def min_fact_month(self):
        return self.query("SELECT CAST(date_trunc('month', min(sale_date)) AS DATE) AS m FROM sales")["m"][0]

    def register_uploaded_table(self, table_name: str, csv_path: Path) -> dict:
        with self._lock:
            escaped_path = csv_path.as_posix().replace("'", "''")
            self.con.sql(
                f"CREATE OR REPLACE TEMP TABLE {table_name} AS SELECT * FROM "
                f"read_csv_auto('{escaped_path}', header=true)"
            )
            cols_info = self.con.sql(f"PRAGMA table_info('{table_name}')").fetchall()
            row_count = self.con.sql(f"SELECT COUNT(*) FROM {table_name}").fetchall()[0][0]

            col_list = [{"name": c[1], "type": str(c[2])} for c in cols_info]
            ALLOWED_TABLES[table_name] = {c[1] for c in cols_info}

            return {
                "table_name": table_name,
                "columns": col_list,
                "row_count": row_count,
            }

    def list_tables(self) -> list[dict]:
        with self._lock:
            tables = self.con.sql("SELECT table_name FROM duckdb_tables()").fetchall()
            res = []
            for t in tables:
                t_name = t[0]
                cols = list(ALLOWED_TABLES.get(t_name, []))
                res.append({"name": t_name, "columns": sorted(cols)})
            return res

