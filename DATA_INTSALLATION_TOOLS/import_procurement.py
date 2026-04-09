import csv
import subprocess
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path


def ensure_pymysql():
    try:
        import pymysql  # noqa: F401
    except ImportError:
        print("PyMySQL not found. Installing...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "PyMySQL"])


def to_int(value):
    if value is None:
        return None
    value = value.strip()
    if value == "":
        return None
    return int(value)


def to_decimal(value):
    if value is None:
        return None
    value = value.strip()
    if value == "":
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        return None


def to_str(value):
    if value is None:
        return None
    value = value.strip()
    return value if value else None


def to_datetime(value):
    if value is None:
        return None
    value = value.strip()
    if value == "":
        return None
    formats = ["%m/%d/%Y %I:%M %p", "%m/%d/%Y", "%-m/%-d/%Y %I:%M %p", "%-m/%-d/%Y"]
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise ValueError(f"Unsupported date format: {value}")


def main():
    ensure_pymysql()
    import pymysql

    base_dir = Path(__file__).resolve().parent
    csv_path = base_dir / "Procurement.csv"

    if not csv_path.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    connection = pymysql.connect(
        host="127.0.0.1",
        port=3306,
        user="root",
        password="d@gc#trun123",
        charset="utf8mb4",
        autocommit=False,
    )

    create_schema_sql = "CREATE DATABASE IF NOT EXISTS `ChainIQ Chat`;"
    use_schema_sql = "USE `ChainIQ Chat`;"

    create_table_sql = """
    CREATE TABLE IF NOT EXISTS `procurement` (
      `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
      `req_number` BIGINT NULL,
      `order_number` BIGINT NULL,
      `req_creator` VARCHAR(255) NULL,
      `req_approver` VARCHAR(255) NULL,
      `creation_date` DATETIME NULL,
      `description` TEXT NULL,
      `type_of_req` VARCHAR(100) NULL,
      `org_id` INT NULL,
      `item_description` VARCHAR(255) NULL,
      `source_subinventory` VARCHAR(100) NULL,
      `destination_subinventory` VARCHAR(100) NULL,
      `unit_price` DECIMAL(18,8) NULL,
      `quantity` DECIMAL(18,4) NULL,
      `source_header_type_name` VARCHAR(255) NULL,
      `shipped_quantity` DECIMAL(18,4) NULL,
      `cancelled_quantity` DECIMAL(18,4) NULL,
      `released_status_name` VARCHAR(100) NULL,
      PRIMARY KEY (`id`),
      KEY `idx_req_number` (`req_number`),
      KEY `idx_order_number` (`order_number`),
      KEY `idx_creation_date` (`creation_date`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
    """

    truncate_sql = "TRUNCATE TABLE `procurement`;"

    insert_sql = """
    INSERT INTO `procurement` (
      `req_number`,
      `order_number`,
      `req_creator`,
      `req_approver`,
      `creation_date`,
      `description`,
      `type_of_req`,
      `org_id`,
      `item_description`,
      `source_subinventory`,
      `destination_subinventory`,
      `unit_price`,
      `quantity`,
      `source_header_type_name`,
      `shipped_quantity`,
      `cancelled_quantity`,
      `released_status_name`
    ) VALUES (
      %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
    );
    """

    rows = []
    last_error = None
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            rows.clear()
            with csv_path.open("r", encoding=encoding, newline="") as file:
                reader = csv.DictReader(file)
                for row in reader:
                    rows.append(
                        (
                            to_int(row.get("req_number")),
                            to_int(row.get("order_number")),
                            to_str(row.get("req_creator")),
                            to_str(row.get("req_approver")),
                            to_datetime(row.get("creation_date")),
                            to_str(row.get("DESCRIPTION")),
                            to_str(row.get("Type of Req")),
                            to_int(row.get("ORG_ID")),
                            to_str(row.get("ITEM_DESCRIPTION")),
                            to_str(row.get("SOURCE_SUBINVENTORY")),
                            to_str(row.get("DESTINATION_SUBINVENTORY")),
                            to_decimal(row.get("UNIT_PRICE")),
                            to_decimal(row.get("QUANTITY")),
                            to_str(row.get("SOURCE_HEADER_TYPE_NAME")),
                            to_decimal(row.get("SHIPPED_QUANTITY")),
                            to_decimal(row.get("CANCELLED_QUANTITY")),
                            to_str(row.get("RELEASED_STATUS_NAME")),
                        )
                    )
            break
        except UnicodeDecodeError as exc:
            last_error = exc
            continue
    else:
        raise last_error

    try:
        with connection.cursor() as cursor:
            cursor.execute(create_schema_sql)
            cursor.execute(use_schema_sql)
            cursor.execute(create_table_sql)
            cursor.execute(truncate_sql)

            batch_size = 1000
            for index in range(0, len(rows), batch_size):
                cursor.executemany(insert_sql, rows[index:index + batch_size])

        connection.commit()
        print(f"Import complete. Inserted {len(rows)} rows into `ChainIQ Chat`.`procurement`.")
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    main()
