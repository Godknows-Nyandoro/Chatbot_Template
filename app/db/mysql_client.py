import pymysql
from pymysql.cursors import DictCursor
import re

from app.core.config import get_settings
from app.core.constants import SQL_BLOCKED_KEYWORDS


class MySQLManager:
    def __init__(self):
        self._database_schema_cache: str | None = None

    def _connection(self):
        settings = get_settings()
        return pymysql.connect(
            host=settings.mysql_host,
            port=settings.mysql_port,
            user=settings.mysql_user,
            password=settings.mysql_password,
            database=settings.mysql_database,
            cursorclass=DictCursor,
            charset="utf8mb4",
            autocommit=True,
        )

    def database_schema_text(self) -> str:
        if self._database_schema_cache is not None:
            return self._database_schema_cache

        settings = get_settings()
        sql = (
            "SELECT table_name, column_name, data_type, is_nullable "
            "FROM information_schema.columns "
            "WHERE table_schema = %s "
            "ORDER BY table_name, ordinal_position"
        )
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(sql, (settings.mysql_database,))
                raw_rows = cursor.fetchall()
        
        if not raw_rows:
            return "No schema available"

        tables = {}
        for row in raw_rows:
            table_name = row.get("table_name") or row.get("TABLE_NAME")
            col_name = row.get("column_name") or row.get("COLUMN_NAME")
            data_type = row.get("data_type") or row.get("DATA_TYPE")
            is_nullable = row.get("is_nullable") or row.get("IS_NULLABLE")
            nullable = "nullable" if is_nullable == "YES" else "not null"
            
            if table_name not in tables:
                tables[table_name] = []
            tables[table_name].append(f"  - {col_name}: {data_type} ({nullable})")

        formatted = []
        for table, cols in tables.items():
            formatted.append(f"Table `{table}`:")
            formatted.extend(cols)

        schema_text = "\n".join(formatted)
        self._database_schema_cache = schema_text
        return schema_text

    def procurement_schema_text(self) -> str:
        settings = get_settings()
        sql = (
            "SELECT column_name, data_type, is_nullable "
            "FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = 'procurement' "
            "ORDER BY ordinal_position"
        )
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(sql, (settings.mysql_database,))
                rows = cursor.fetchall()

        if not rows:
            return "procurement table schema is unavailable"

        formatted = []
        for row in rows:
            col_name = row.get("column_name") or row.get("COLUMN_NAME")
            data_type = row.get("data_type") or row.get("DATA_TYPE")
            is_nullable = row.get("is_nullable") or row.get("IS_NULLABLE")
            nullable = "nullable" if is_nullable == "YES" else "not null"
            formatted.append(f"- {col_name}: {data_type} ({nullable})")
        return "\n".join(formatted)

    @staticmethod
    def _has_statement_separator(query: str) -> bool:
        in_single = False
        in_double = False
        escaped = False

        for char in query:
            if escaped:
                escaped = False
                continue

            if char == "\\":
                escaped = True
                continue

            if char == "'" and not in_double:
                in_single = not in_single
                continue

            if char == '"' and not in_single:
                in_double = not in_double
                continue

            if char == ";" and not in_single and not in_double:
                return True

        return False

    def validate_query(self, sql_query: str) -> str:
        query = sql_query.strip().replace("```sql", "").replace("```", "").strip().rstrip(";")
        lowered = query.lower()

        if not (lowered.startswith("select") or lowered.startswith("with")):
            raise ValueError("Only SELECT queries are allowed")
        if "procurement" not in lowered:
            raise ValueError("Query must target the procurement table")
        if self._has_statement_separator(query):
            raise ValueError("Multiple SQL statements are not allowed")

        tokens = re.findall(r"[a-z_]+", lowered)
        blocked = SQL_BLOCKED_KEYWORDS.intersection(tokens)
        if blocked:
            raise ValueError(f"Blocked SQL keyword(s): {', '.join(sorted(blocked))}")

        return query

    def execute_select(self, sql_query: str, max_rows: int) -> tuple[list[dict], str]:
        validated = self.validate_query(sql_query)
        lowered = validated.lower()
        final_query = validated
        has_limit = re.search(r"\blimit\s+\d+\b", lowered) is not None
        if not has_limit:
            final_query = f"{validated} LIMIT {max_rows}"

        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(final_query)
                rows = cursor.fetchall()
        return rows, final_query


mysql_manager = MySQLManager()
