import csv
import json
import logging
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pymysql

DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 3306,
    "user": "root",
    "password": "d@gc#trun123",
    "database": "ChainIQ Chat",
    "charset": "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor,
}

OUTPUT_CSV = "faq_output.csv"
LOG_FILE = "faq_generation.log"

FAQ_ITEMS = [
    {
        "question": "1. What is the status of Requisition Number 209970?",
        "sql": """
            SELECT
                req_number,
                GROUP_CONCAT(DISTINCT released_status_name ORDER BY released_status_name) AS statuses,
                COUNT(*) AS line_items
            FROM procurement
            WHERE req_number = 209970
            GROUP BY req_number
        """,
    },
    {
        "question": "2. Has ORDER_NUMBER 571605 been shipped?",
        "sql": """
            SELECT
                order_number,
                CASE
                    WHEN SUM(CASE WHEN released_status_name = 'Shipped' THEN 1 ELSE 0 END) > 0 THEN 'Yes'
                    ELSE 'No'
                END AS has_been_shipped,
                COUNT(*) AS line_items
            FROM procurement
            WHERE order_number = 571605
            GROUP BY order_number
        """,
    },
    {
        "question": "3. Show me all the line items for Order Number 571605.",
        "sql": """
            SELECT
                req_number,
                order_number,
                req_creator,
                req_approver,
                creation_date,
                item_description,
                unit_price,
                quantity,
                shipped_quantity,
                cancelled_quantity,
                released_status_name
            FROM procurement
            WHERE order_number = 571605
            ORDER BY id
        """,
    },
    {
        "question": "4. What is the total quantity ordered on Req 209992?",
        "sql": """
            SELECT
                req_number,
                SUM(quantity) AS total_quantity_ordered
            FROM procurement
            WHERE req_number = 209992
            GROUP BY req_number
        """,
    },
    {
        "question": "5. Who approved Requisition 210129?",
        "sql": """
            SELECT
                req_number,
                GROUP_CONCAT(DISTINCT req_approver ORDER BY req_approver SEPARATOR '; ') AS approvers
            FROM procurement
            WHERE req_number = 210129
            GROUP BY req_number
        """,
    },
    {
        "question": "6. What is the unit price of Diesel DFI on Req 210091?",
        "sql": """
            SELECT
                req_number,
                item_description,
                GROUP_CONCAT(DISTINCT unit_price ORDER BY unit_price) AS unit_prices
            FROM procurement
            WHERE req_number = 210091
              AND item_description = 'Diesel DFI'
            GROUP BY req_number, item_description
        """,
    },
    {
        "question": "7. Was there any cancelled quantity on Order 571605?",
        "sql": """
            SELECT
                order_number,
                SUM(COALESCE(cancelled_quantity, 0)) AS total_cancelled_quantity,
                CASE
                    WHEN SUM(COALESCE(cancelled_quantity, 0)) > 0 THEN 'Yes'
                    ELSE 'No'
                END AS has_cancelled_quantity
            FROM procurement
            WHERE order_number = 571605
            GROUP BY order_number
        """,
    },
    {
        "question": "8. When was Requisition 210352 created?",
        "sql": """
            SELECT
                req_number,
                MIN(creation_date) AS created_at
            FROM procurement
            WHERE req_number = 210352
            GROUP BY req_number
        """,
    },
    {
        "question": "9. Show me all requisitions approved by BANDA, EDWIN in March 2025.",
        "sql": """
            SELECT
                req_number,
                req_approver,
                MIN(creation_date) AS first_seen_date,
                COUNT(*) AS lines_approved
            FROM procurement
            WHERE UPPER(TRIM(req_approver)) = 'BANDA, EDWIN'
              AND creation_date >= '2025-03-01'
              AND creation_date < '2025-04-01'
            GROUP BY req_number, req_approver
            ORDER BY first_seen_date, req_number
        """,
    },
    {
        "question": "10. List the top 5 requesters by total quantity ordered.",
        "sql": """
            SELECT
                req_creator,
                SUM(quantity) AS total_quantity_ordered
            FROM procurement
            GROUP BY req_creator
            ORDER BY total_quantity_ordered DESC
            LIMIT 5
        """,
    },
    {
        "question": "11. Which approver has approved the highest total value of fuel (Unit Price * Quantity)?",
        "sql": """
            SELECT
                req_approver,
                SUM(unit_price * quantity) AS total_approved_value
            FROM procurement
            GROUP BY req_approver
            ORDER BY total_approved_value DESC
            LIMIT 1
        """,
    },
    {
        "question": "12. Show me all requisitions where the Requester and Approver are the same person (self approval).",
        "sql": """
            SELECT
                req_number,
                req_creator,
                req_approver,
                COUNT(*) AS line_items
            FROM procurement
            WHERE UPPER(TRIM(req_creator)) = UPPER(TRIM(req_approver))
            GROUP BY req_number, req_creator, req_approver
            ORDER BY req_number
        """,
    },
    {
        "question": "13. How many requisitions did SAINI, GIFT create last month?",
        "sql": """
            WITH max_dt AS (
                SELECT MAX(creation_date) AS max_creation_date FROM procurement
            ),
            month_window AS (
                SELECT
                    DATE_SUB(DATE_FORMAT(max_creation_date, '%Y-%m-01'), INTERVAL 1 MONTH) AS start_date,
                    DATE_FORMAT(max_creation_date, '%Y-%m-01') AS end_date
                FROM max_dt
            )
            SELECT
                'SAINI, GIFT' AS req_creator,
                COUNT(DISTINCT p.req_number) AS requisitions_created_last_month
            FROM procurement p
            CROSS JOIN month_window w
            WHERE UPPER(TRIM(p.req_creator)) = 'SAINI, GIFT'
              AND p.creation_date >= w.start_date
              AND p.creation_date < w.end_date
        """,
    },
    {
        "question": "14. Find all requisitions where the Approver is KAWADZA, CLEMENCE and the Type is INTERNAL.",
        "sql": """
            SELECT
                req_number,
                req_approver,
                type_of_req,
                COUNT(*) AS line_items
            FROM procurement
            WHERE UPPER(TRIM(req_approver)) = 'KAWADZA, CLEMENCE'
              AND UPPER(TRIM(type_of_req)) = 'INTERNAL'
            GROUP BY req_number, req_approver, type_of_req
            ORDER BY req_number
        """,
    },
    {
        "question": "15. Which approver takes the longest time to approve a requisition (on average)?",
        "sql": """
            SELECT
                'Not computable from current table: approval timestamp is not available in procurement data.' AS note
            FROM procurement
            LIMIT 1
        """,
    },
    {
        "question": "16. What is the total spend (Unit Price * Quantity) for all Petrol DFI items in March 2025?",
        "sql": """
            SELECT
                SUM(unit_price * quantity) AS total_spend_petrol_march_2025
            FROM procurement
            WHERE item_description = 'Petrol DFI'
              AND creation_date >= '2025-03-01'
              AND creation_date < '2025-04-01'
        """,
    },
    {
        "question": "17. Calculate the total value of Shipped orders for Diesel DFI in March.",
        "sql": """
            SELECT
                SUM(unit_price * quantity) AS total_shipped_value_diesel_march
            FROM procurement
            WHERE item_description = 'Diesel DFI'
              AND released_status_name = 'Shipped'
              AND creation_date >= '2025-03-01'
              AND creation_date < '2025-04-01'
        """,
    },
    {
        "question": "18. Show me the top 10 most expensive individual line items (by UNIT_PRICE).",
        "sql": """
            SELECT
                req_number,
                order_number,
                item_description,
                unit_price,
                quantity,
                (unit_price * quantity) AS line_value
            FROM procurement
            ORDER BY unit_price DESC
            LIMIT 10
        """,
    },
    {
        "question": "19. What is the average price paid for Petrol DFI per liter?",
        "sql": """
            SELECT
                AVG(unit_price) AS avg_unit_price_petrol_dfi
            FROM procurement
            WHERE item_description = 'Petrol DFI'
        """,
    },
    {
        "question": "20. Which ORG_ID (Department) spent the most money in March?",
        "sql": """
            SELECT
                org_id,
                SUM(unit_price * quantity) AS total_spend
            FROM procurement
            WHERE creation_date >= '2025-03-01'
              AND creation_date < '2025-04-01'
            GROUP BY org_id
            ORDER BY total_spend DESC
            LIMIT 1
        """,
    },
    {
        "question": "21. Show the total quantity of Diesel DFI ordered from SOURCE_SUBINVENTORY = PFW.",
        "sql": """
            SELECT
                item_description,
                source_subinventory,
                SUM(quantity) AS total_quantity
            FROM procurement
            WHERE item_description = 'Diesel DFI'
              AND source_subinventory = 'PFW'
            GROUP BY item_description, source_subinventory
        """,
    },
    {
        "question": "22. What is the total financial value of orders with RELEASED_STATUS_NAME = Shipped?",
        "sql": """
            SELECT
                SUM(unit_price * quantity) AS total_financial_value_shipped
            FROM procurement
            WHERE released_status_name = 'Shipped'
        """,
    },
    {
        "question": "23. Compare the total spend on Petrol DFI vs Diesel DFI for the month.",
        "sql": """
            SELECT
                item_description,
                SUM(unit_price * quantity) AS total_spend
            FROM procurement
            WHERE item_description IN ('Petrol DFI', 'Diesel DFI')
              AND creation_date >= '2025-03-01'
              AND creation_date < '2025-04-01'
            GROUP BY item_description
            ORDER BY total_spend DESC
        """,
    },
    {
        "question": "24. Find any requisitions where the SHIPPED_QUANTITY is greater than the QUANTITY.",
        "sql": """
            SELECT
                req_number,
                order_number,
                item_description,
                quantity,
                shipped_quantity
            FROM procurement
            WHERE shipped_quantity > quantity
            ORDER BY req_number, order_number
        """,
    },
    {
        "question": "25. List all line items where UNIT_PRICE is zero or null.",
        "sql": """
            SELECT
                req_number,
                order_number,
                item_description,
                unit_price,
                quantity
            FROM procurement
            WHERE unit_price IS NULL
               OR unit_price = 0
            ORDER BY req_number, order_number
        """,
    },
    {
        "question": "26. Show me requisitions where the DESCRIPTION does not contain the ITEM_DESCRIPTION (e.g., description says Petrol but item says Diesel).",
        "sql": """
            SELECT
                req_number,
                order_number,
                description,
                item_description
            FROM procurement
            WHERE
                (
                    LOWER(description) LIKE '%petrol%'
                    AND LOWER(item_description) LIKE '%diesel%'
                )
                OR
                (
                    LOWER(description) LIKE '%diesel%'
                    AND LOWER(item_description) LIKE '%petrol%'
                )
            ORDER BY req_number, order_number
        """,
    },
    {
        "question": "27. Find duplicate ORDER_NUMBER entries (like 571605) and show me how many lines each has.",
        "sql": """
            SELECT
                order_number,
                COUNT(*) AS line_count
            FROM procurement
            GROUP BY order_number
            HAVING COUNT(*) > 1
            ORDER BY line_count DESC, order_number
        """,
    },
    {
        "question": "28. Are there any requisitions missing a Req Approver?",
        "sql": """
            SELECT
                req_number,
                order_number,
                req_creator,
                req_approver
            FROM procurement
            WHERE req_approver IS NULL
               OR TRIM(req_approver) = ''
            ORDER BY req_number, order_number
        """,
    },
    {
        "question": "29. Find rows where CANCELLED_QUANTITY is greater than 0 but RELEASED_STATUS_NAME is still Shipped.",
        "sql": """
            SELECT
                req_number,
                order_number,
                item_description,
                cancelled_quantity,
                released_status_name
            FROM procurement
            WHERE COALESCE(cancelled_quantity, 0) > 0
              AND released_status_name = 'Shipped'
            ORDER BY req_number, order_number
        """,
    },
    {
        "question": "30. List all orders where the DESTINATION_SUBINVENTORY is empty (like the first row).",
        "sql": """
            SELECT
                req_number,
                order_number,
                item_description,
                source_subinventory,
                destination_subinventory
            FROM procurement
            WHERE destination_subinventory IS NULL
               OR TRIM(destination_subinventory) = ''
            ORDER BY req_number, order_number
        """,
    },
    {
        "question": "31. How many requisitions were created each week in March?",
        "sql": """
            SELECT
                YEARWEEK(creation_date, 3) AS iso_yearweek,
                MIN(DATE(creation_date)) AS week_start_date,
                COUNT(DISTINCT req_number) AS requisitions_created
            FROM procurement
            WHERE creation_date >= '2025-03-01'
              AND creation_date < '2025-04-01'
            GROUP BY YEARWEEK(creation_date, 3)
            ORDER BY iso_yearweek
        """,
    },
    {
        "question": "32. What day of the week has the highest number of requisitions created?",
        "sql": """
            SELECT
                DAYNAME(creation_date) AS day_name,
                COUNT(DISTINCT req_number) AS requisitions_created
            FROM procurement
            GROUP BY DAYNAME(creation_date)
            ORDER BY requisitions_created DESC
            LIMIT 1
        """,
    },
    {
        "question": "33. Show me all requisitions created on a weekend (e.g., March 1st, 2025 was a Saturday).",
        "sql": """
            SELECT
                req_number,
                MIN(creation_date) AS created_at,
                DAYNAME(MIN(creation_date)) AS day_name
            FROM procurement
            WHERE DAYOFWEEK(creation_date) IN (1, 7)
            GROUP BY req_number
            ORDER BY created_at, req_number
        """,
    },
    {
        "question": "34. What is the total quantity ordered per day for the last week of March?",
        "sql": """
            SELECT
                DATE(creation_date) AS order_date,
                SUM(quantity) AS total_quantity
            FROM procurement
            WHERE creation_date >= '2025-03-25'
              AND creation_date < '2025-04-01'
            GROUP BY DATE(creation_date)
            ORDER BY order_date
        """,
    },
    {
        "question": "35. Compare the total liters ordered in Week 1 of March vs Week 4 of March.",
        "sql": """
            SELECT
                CASE
                    WHEN DATE(creation_date) BETWEEN '2025-03-01' AND '2025-03-07' THEN 'Week 1 (Mar 1-7)'
                    WHEN DATE(creation_date) BETWEEN '2025-03-22' AND '2025-03-28' THEN 'Week 4 (Mar 22-28)'
                END AS week_bucket,
                SUM(quantity) AS total_liters
            FROM procurement
            WHERE DATE(creation_date) BETWEEN '2025-03-01' AND '2025-03-07'
               OR DATE(creation_date) BETWEEN '2025-03-22' AND '2025-03-28'
            GROUP BY week_bucket
            ORDER BY week_bucket
        """,
    },
    {
        "question": "36. List all orders that originated from SOURCE_SUBINVENTORY = SHF.",
        "sql": """
            SELECT
                order_number,
                req_number,
                item_description,
                source_subinventory,
                quantity,
                shipped_quantity
            FROM procurement
            WHERE source_subinventory = 'SHF'
            ORDER BY order_number, req_number
        """,
    },
    {
        "question": "37. Show me all line items where SHIPPED_QUANTITY is less than QUANTITY (partially shipped).",
        "sql": """
            SELECT
                req_number,
                order_number,
                item_description,
                quantity,
                shipped_quantity,
                (quantity - shipped_quantity) AS unshipped_quantity
            FROM procurement
            WHERE shipped_quantity IS NOT NULL
              AND quantity IS NOT NULL
              AND shipped_quantity < quantity
            ORDER BY req_number, order_number
        """,
    },
    {
        "question": "38. What is the most common SOURCE_HEADER_TYPE_NAME?",
        "sql": """
            SELECT
                source_header_type_name,
                COUNT(*) AS occurrences
            FROM procurement
            GROUP BY source_header_type_name
            ORDER BY occurrences DESC
            LIMIT 1
        """,
    },
    {
        "question": "39. Find all orders where SOURCE_SUBINVENTORY and DESTINATION_SUBINVENTORY are different (e.g., SHF to PFW).",
        "sql": """
            SELECT
                order_number,
                req_number,
                source_subinventory,
                destination_subinventory,
                item_description,
                quantity
            FROM procurement
            WHERE source_subinventory IS NOT NULL
              AND destination_subinventory IS NOT NULL
              AND TRIM(source_subinventory) <> ''
              AND TRIM(destination_subinventory) <> ''
              AND source_subinventory <> destination_subinventory
            ORDER BY order_number, req_number
        """,
    },
    {
        "question": "40. Show the total shipped quantity for each ITEM_DESCRIPTION.",
        "sql": """
            SELECT
                item_description,
                SUM(COALESCE(shipped_quantity, 0)) AS total_shipped_quantity
            FROM procurement
            GROUP BY item_description
            ORDER BY total_shipped_quantity DESC
        """,
    },
    {
        "question": "41. Who are the top 3 requesters for Diesel DFI vs Petrol DFI?",
        "sql": """
            WITH ranked AS (
                SELECT
                    item_description,
                    req_creator,
                    SUM(quantity) AS total_quantity,
                    ROW_NUMBER() OVER (
                        PARTITION BY item_description
                        ORDER BY SUM(quantity) DESC
                    ) AS row_num
                FROM procurement
                WHERE item_description IN ('Diesel DFI', 'Petrol DFI')
                GROUP BY item_description, req_creator
            )
            SELECT
                item_description,
                req_creator,
                total_quantity,
                row_num AS rank_position
            FROM ranked
            WHERE row_num <= 3
            ORDER BY item_description, rank_position
        """,
    },
    {
        "question": "42. Show me the average UNIT_PRICE of Diesel DFI for each week of March (did price change?).",
        "sql": """
            SELECT
                YEARWEEK(creation_date, 3) AS iso_yearweek,
                AVG(unit_price) AS avg_unit_price_diesel
            FROM procurement
            WHERE item_description = 'Diesel DFI'
              AND creation_date >= '2025-03-01'
              AND creation_date < '2025-04-01'
            GROUP BY YEARWEEK(creation_date, 3)
            ORDER BY iso_yearweek
        """,
    },
    {
        "question": "43. Find requisitions where the CREATION_DATE is after the expected month (e.g., a requisition for March fuel created in April).",
        "sql": """
            WITH parsed AS (
                SELECT
                    req_number,
                    order_number,
                    creation_date,
                    description,
                    CASE
                        WHEN LOWER(description) LIKE '%january%' THEN 1
                        WHEN LOWER(description) LIKE '%february%' THEN 2
                        WHEN LOWER(description) LIKE '%march%' THEN 3
                        WHEN LOWER(description) LIKE '%april%' THEN 4
                        WHEN LOWER(description) LIKE '%may%' THEN 5
                        WHEN LOWER(description) LIKE '%june%' THEN 6
                        WHEN LOWER(description) LIKE '%july%' THEN 7
                        WHEN LOWER(description) LIKE '%august%' THEN 8
                        WHEN LOWER(description) LIKE '%september%' THEN 9
                        WHEN LOWER(description) LIKE '%october%' THEN 10
                        WHEN LOWER(description) LIKE '%november%' THEN 11
                        WHEN LOWER(description) LIKE '%december%' THEN 12
                        ELSE NULL
                    END AS expected_month,
                    CAST(
                        COALESCE(
                            NULLIF(REGEXP_SUBSTR(description, '20[0-9]{2}'), ''),
                            YEAR(creation_date)
                        ) AS UNSIGNED
                    ) AS expected_year
                FROM procurement
            )
            SELECT
                req_number,
                order_number,
                creation_date,
                description,
                expected_month,
                expected_year
            FROM parsed
            WHERE expected_month IS NOT NULL
              AND DATE(creation_date) > LAST_DAY(STR_TO_DATE(CONCAT(expected_year, '-', expected_month, '-01'), '%Y-%m-%d'))
            ORDER BY creation_date
        """,
    },
    {
        "question": "44. Which requester has the highest average order quantity?",
        "sql": """
            SELECT
                req_creator,
                AVG(quantity) AS avg_order_quantity
            FROM procurement
            GROUP BY req_creator
            ORDER BY avg_order_quantity DESC
            LIMIT 1
        """,
    },
    {
        "question": "45. Show me all requisitions for a specific vehicle or project (e.g., search DESCRIPTION for AEK 8217 or Norton Shop).",
        "sql": """
            SELECT
                req_number,
                order_number,
                req_creator,
                req_approver,
                creation_date,
                description,
                item_description,
                quantity
            FROM procurement
            WHERE UPPER(description) LIKE '%AEK 8217%'
               OR UPPER(description) LIKE '%NORTON SHOP%'
            ORDER BY creation_date, req_number
        """,
    },
    {
        "question": "46. Create a summary table showing Req Approver, total lines approved, and total value approved.",
        "sql": """
            SELECT
                req_approver,
                COUNT(*) AS total_lines_approved,
                SUM(unit_price * quantity) AS total_value_approved
            FROM procurement
            GROUP BY req_approver
            ORDER BY total_value_approved DESC
        """,
    },
    {
        "question": "47. List all ITEM_DESCRIPTION values that appear only once (unique items).",
        "sql": """
            SELECT
                item_description,
                COUNT(*) AS occurrences
            FROM procurement
            GROUP BY item_description
            HAVING COUNT(*) = 1
            ORDER BY item_description
        """,
    },
    {
        "question": "48. Which combination of SOURCE_SUBINVENTORY and DESTINATION_SUBINVENTORY is most common?",
        "sql": """
            SELECT
                COALESCE(NULLIF(TRIM(source_subinventory), ''), '(empty)') AS source_subinventory,
                COALESCE(NULLIF(TRIM(destination_subinventory), ''), '(empty)') AS destination_subinventory,
                COUNT(*) AS occurrences
            FROM procurement
            GROUP BY
                COALESCE(NULLIF(TRIM(source_subinventory), ''), '(empty)'),
                COALESCE(NULLIF(TRIM(destination_subinventory), ''), '(empty)')
            ORDER BY occurrences DESC
            LIMIT 1
        """,
    },
    {
        "question": "49. Find any orders where the UNIT_PRICE is more than 10% higher than the average price for that item.",
        "sql": """
            SELECT
                p.req_number,
                p.order_number,
                p.item_description,
                p.unit_price,
                a.avg_unit_price,
                (p.unit_price - a.avg_unit_price) AS price_diff
            FROM procurement p
            JOIN (
                SELECT
                    item_description,
                    AVG(unit_price) AS avg_unit_price
                FROM procurement
                WHERE unit_price IS NOT NULL
                GROUP BY item_description
            ) a
              ON p.item_description = a.item_description
            WHERE p.unit_price > a.avg_unit_price * 1.10
            ORDER BY price_diff DESC
        """,
    },
    {
        "question": "50. Show me all requisitions where the same Req number has different Req creator names.",
        "sql": """
            SELECT
                req_number,
                COUNT(DISTINCT UPPER(TRIM(req_creator))) AS distinct_creators,
                GROUP_CONCAT(DISTINCT req_creator ORDER BY req_creator SEPARATOR '; ') AS creator_names,
                COUNT(*) AS line_items
            FROM procurement
            GROUP BY req_number
            HAVING COUNT(DISTINCT UPPER(TRIM(req_creator))) > 1
            ORDER BY req_number
        """,
    },
]


def json_serializer(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def sanitize_sql(sql):
    return " ".join(sql.split())


def format_number(value):
    if value is None:
        return "0"
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, (int, float)):
        if abs(value - int(value)) < 1e-9:
            return str(int(value))
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return str(value)


def format_value(value):
    if value is None:
        return "N/A"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format_number(value)
    if isinstance(value, float):
        return format_number(value)
    return str(value)


def short_list(values, limit=5):
    clean_values = [str(v) for v in values if v is not None and str(v).strip()]
    if not clean_values:
        return "N/A"
    return ", ".join(clean_values)


def unique_ordered(values):
    seen = set()
    result = []
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if not text:
            continue
        if text not in seen:
            seen.add(text)
            result.append(text)
    return result


def concise_answer(question_number, rows):
    if not rows:
        return "No data"

    first = rows[0]

    if question_number == 1:
        return format_value(first.get("statuses"))
    if question_number == 2:
        return format_value(first.get("has_been_shipped"))
    if question_number == 3:
        line_items = [
            f"{format_value(r.get('item_description'))} ({format_number(r.get('quantity'))})"
            for r in rows
        ]
        return f"count={len(rows)}; {short_list(line_items)}"
    if question_number == 4:
        return format_number(first.get("total_quantity_ordered"))
    if question_number == 5:
        return format_value(first.get("approvers"))
    if question_number == 6:
        return format_value(first.get("unit_prices"))
    if question_number == 7:
        return f"{format_value(first.get('has_cancelled_quantity'))} (cancelled: {format_number(first.get('total_cancelled_quantity'))})"
    if question_number == 8:
        return format_value(first.get("created_at"))
    if question_number == 9:
        reqs = unique_ordered([r.get("req_number") for r in rows])
        return f"count={len(reqs)}; {short_list(reqs)}"
    if question_number == 10:
        top = [f"{r.get('req_creator')} ({format_number(r.get('total_quantity_ordered'))})" for r in rows]
        return short_list(top, limit=5)
    if question_number == 11:
        return f"{format_value(first.get('req_approver'))} ({format_number(first.get('total_approved_value'))})"
    if question_number == 12:
        reqs = unique_ordered([r.get("req_number") for r in rows])
        return f"count={len(reqs)}; {short_list(reqs)}"
    if question_number == 13:
        return format_number(first.get("requisitions_created_last_month"))
    if question_number == 14:
        reqs = unique_ordered([r.get("req_number") for r in rows])
        return f"count={len(reqs)}; {short_list(reqs)}"
    if question_number == 15:
        return format_value(first.get("note"))
    if question_number == 16:
        return format_number(first.get("total_spend_petrol_march_2025"))
    if question_number == 17:
        return format_number(first.get("total_shipped_value_diesel_march"))
    if question_number == 18:
        entries = [
            f"Order {format_value(r.get('order_number'))}: {format_number(r.get('unit_price'))}"
            for r in rows
        ]
        return f"count={len(rows)}; {short_list(entries)}"
    if question_number == 19:
        return format_number(first.get("avg_unit_price_petrol_dfi"))
    if question_number == 20:
        return f"ORG_ID {format_value(first.get('org_id'))} ({format_number(first.get('total_spend'))})"
    if question_number == 21:
        return format_number(first.get("total_quantity"))
    if question_number == 22:
        return format_number(first.get("total_financial_value_shipped"))
    if question_number == 23:
        pairs = [f"{r.get('item_description')}: {format_number(r.get('total_spend'))}" for r in rows]
        return short_list(pairs, limit=2)
    if question_number == 24:
        reqs = unique_ordered([r.get("req_number") for r in rows])
        return f"count={len(rows)}; requisitions={short_list(reqs)}"
    if question_number == 25:
        entries = [f"Order {format_value(r.get('order_number'))}" for r in rows]
        return f"count={len(rows)}; {short_list(unique_ordered(entries))}"
    if question_number == 26:
        reqs = unique_ordered([r.get("req_number") for r in rows])
        return f"count={len(rows)}; requisitions={short_list(reqs)}"
    if question_number == 27:
        orders = unique_ordered([r.get("order_number") for r in rows])
        return f"count={len(orders)}; {short_list(orders)}"
    if question_number == 28:
        reqs = unique_ordered([r.get("req_number") for r in rows])
        return f"count={len(rows)}; requisitions={short_list(reqs)}"
    if question_number == 29:
        orders = unique_ordered([r.get("order_number") for r in rows])
        return f"count={len(rows)}; orders={short_list(orders)}"
    if question_number == 30:
        orders = unique_ordered([r.get("order_number") for r in rows])
        return f"count={len(rows)}; orders={short_list(orders)}"
    if question_number == 31:
        return f"{len(rows)} weekly buckets"
    if question_number == 32:
        return f"{format_value(first.get('day_name'))} ({format_number(first.get('requisitions_created'))})"
    if question_number == 33:
        reqs = unique_ordered([r.get("req_number") for r in rows])
        return f"count={len(reqs)}; {short_list(reqs)}"
    if question_number == 34:
        return f"{len(rows)} days"
    if question_number == 35:
        items = [f"{r.get('week_bucket')}: {format_number(r.get('total_liters'))}" for r in rows]
        return short_list(items, limit=2)
    if question_number == 36:
        orders = unique_ordered([r.get("order_number") for r in rows])
        return f"count={len(rows)}; orders={short_list(orders)}"
    if question_number == 37:
        orders = unique_ordered([r.get("order_number") for r in rows])
        return f"count={len(rows)}; orders={short_list(orders)}"
    if question_number == 38:
        return f"{format_value(first.get('source_header_type_name'))} ({format_number(first.get('occurrences'))})"
    if question_number == 39:
        orders = unique_ordered([r.get("order_number") for r in rows])
        return f"count={len(rows)}; orders={short_list(orders)}"
    if question_number == 40:
        items = [f"{r.get('item_description')}: {format_number(r.get('total_shipped_quantity'))}" for r in rows]
        return short_list(items, limit=5)
    if question_number == 41:
        entries = [
            f"{format_value(r.get('item_description'))} - {format_value(r.get('req_creator'))} ({format_number(r.get('total_quantity'))})"
            for r in rows
        ]
        return f"count={len(rows)}; {short_list(entries)}"
    if question_number == 42:
        entries = [
            f"{format_value(r.get('iso_yearweek'))}: {format_number(r.get('avg_unit_price_diesel'))}"
            for r in rows
        ]
        return f"count={len(rows)}; {short_list(entries)}"
    if question_number == 43:
        reqs = unique_ordered([r.get("req_number") for r in rows])
        return f"count={len(reqs)}; {short_list(reqs)}"
    if question_number == 44:
        return f"{format_value(first.get('req_creator'))} ({format_number(first.get('avg_order_quantity'))})"
    if question_number == 45:
        reqs = unique_ordered([r.get("req_number") for r in rows])
        return f"count={len(reqs)}; {short_list(reqs)}"
    if question_number == 46:
        approvers = unique_ordered([r.get("req_approver") for r in rows])
        return f"count={len(approvers)}; {short_list(approvers)}"
    if question_number == 47:
        items = unique_ordered([r.get("item_description") for r in rows])
        return f"count={len(items)}; {short_list(items)}"
    if question_number == 48:
        return f"{format_value(first.get('source_subinventory'))} -> {format_value(first.get('destination_subinventory'))} ({format_number(first.get('occurrences'))})"
    if question_number == 49:
        orders = unique_ordered([r.get("order_number") for r in rows])
        return f"count={len(rows)}; orders={short_list(orders)}"
    if question_number == 50:
        reqs = unique_ordered([r.get("req_number") for r in rows])
        return f"count={len(reqs)}; {short_list(reqs)}"

    if len(rows) == 1:
        if len(first) == 1:
            return format_value(next(iter(first.values())))
        return "; ".join([f"{k}: {format_value(v)}" for k, v in first.items()])

    return f"{len(rows)} rows"


def setup_logger(log_path: Path):
    logger = logging.getLogger("faq-generator")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")

    file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    return logger


def main():
    base_dir = Path(__file__).resolve().parent
    output_csv_path = base_dir / OUTPUT_CSV
    log_file_path = base_dir / LOG_FILE
    logger = setup_logger(log_file_path)

    logger.info("Starting FAQ generation.")
    logger.info("Output CSV path: %s", output_csv_path)
    logger.info("Log file path: %s", log_file_path)

    connection = pymysql.connect(**DB_CONFIG)
    logger.info("Connected to MySQL database `%s` on %s:%s", DB_CONFIG["database"], DB_CONFIG["host"], DB_CONFIG["port"])

    with connection.cursor() as cursor, output_csv_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["question", "sql_query", "output"])
        logger.info("CSV header written.")

        for idx, item in enumerate(FAQ_ITEMS, start=1):
            question = item["question"]
            sql_query = item["sql"].strip()
            sql_one_line = sanitize_sql(sql_query)

            logger.info("[%d/%d] Running query for question: %s", idx, len(FAQ_ITEMS), question)
            started_at = time.perf_counter()

            cursor.execute(sql_query)
            rows = cursor.fetchall()

            duration_ms = (time.perf_counter() - started_at) * 1000
            logger.info("[%d/%d] Query executed in %.2f ms. Rows returned: %d", idx, len(FAQ_ITEMS), duration_ms, len(rows))

            output_text = concise_answer(idx, rows)
            logger.info("[%d/%d] Concise answer: %s", idx, len(FAQ_ITEMS), output_text)

            writer.writerow([question, sql_one_line, output_text])
            logger.info("[%d/%d] Question inserted into FAQ CSV.", idx, len(FAQ_ITEMS))

    connection.close()
    logger.info("MySQL connection closed.")
    logger.info("FAQ generation completed successfully.")


if __name__ == "__main__":
    main()
