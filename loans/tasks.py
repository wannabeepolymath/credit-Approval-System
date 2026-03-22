from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from celery import shared_task
from celery.signals import worker_ready
from django.db import connection, transaction
from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel

from .models import Customer, Loan


BASE_DIR = Path(__file__).resolve().parent.parent


def reset_pk_sequences_after_explicit_inserts() -> None:
    """
    After bulk_create with explicit PKs, PostgreSQL sequences stay behind.
    Align sequences to MAX(pk) so new rows get the next id (same idea as
    connection.ops.sequence_reset_sql, but Django's helper only matches
    AutoField, not BigAutoField — our models use BigAutoField PKs).
    """
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        for model in (Customer, Loan):
            tbl = model._meta.db_table
            col = model._meta.pk.column
            tbl_q = qn(tbl)
            col_q = qn(col)
            cursor.execute(
                f"""
                SELECT setval(
                    pg_get_serial_sequence(%s, %s),
                    COALESCE((SELECT MAX({col_q}) FROM {tbl_q}), 1),
                    (SELECT MAX({col_q}) FROM {tbl_q}) IS NOT NULL
                )
                """,
                [tbl, col],
            )


def _normalize_header(header: Any) -> str:
    return str(header).strip().lower().replace(" ", "_")


def _parse_excel_date(value: Any) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, (int, float)):
        return from_excel(value).date()
    if isinstance(value, str):
        return datetime.fromisoformat(value).date()
    raise ValueError(f"Unsupported date value: {value}")


@shared_task
def ingest_customer_data() -> str:
    # Do not short-circuit when any row exists (e.g. a /register row): always upsert via bulk_create + ignore_conflicts.
    file_path = BASE_DIR / "customer_data.xlsx"
    workbook = load_workbook(filename=file_path, data_only=True)
    sheet = workbook.active

    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        return "Customer workbook is empty"

    header_map = {_normalize_header(name): idx for idx, name in enumerate(rows[0])}

    required = [
        "customer_id",
        "first_name",
        "last_name",
        "age",
        "phone_number",
        "monthly_salary",
        "approved_limit",
    ]
    for key in required:
        if key not in header_map:
            raise ValueError(f"Missing required column in customer_data.xlsx: {key}")

    customers = []
    for row in rows[1:]:
        if row[header_map["customer_id"]] is None:
            continue
        customers.append(
            Customer(
                customer_id=int(row[header_map["customer_id"]]),
                first_name=str(row[header_map["first_name"]]),
                last_name=str(row[header_map["last_name"]]),
                age=int(row[header_map["age"]]),
                phone_number=int(row[header_map["phone_number"]]),
                monthly_salary=int(row[header_map["monthly_salary"]]),
                approved_limit=int(row[header_map["approved_limit"]]),
                current_debt=0.0,
            )
        )

    with transaction.atomic():
        Customer.objects.bulk_create(customers, ignore_conflicts=True)

    return f"Ingested {len(customers)} customers"


@shared_task
def ingest_loan_data() -> str:
    file_path = BASE_DIR / "loan_data.xlsx"
    workbook = load_workbook(filename=file_path, data_only=True)
    sheet = workbook.active

    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        return "Loan workbook is empty"

    header_map = {_normalize_header(name): idx for idx, name in enumerate(rows[0])}

    required = [
        "customer_id",
        "loan_id",
        "loan_amount",
        "tenure",
        "interest_rate",
        "monthly_payment",
        "emis_paid_on_time",
        "date_of_approval",
        "end_date",
    ]
    for key in required:
        if key not in header_map:
            raise ValueError(f"Missing required column in loan_data.xlsx: {key}")

    customer_ids = set(Customer.objects.values_list("customer_id", flat=True))
    loans = []
    for row in rows[1:]:
        customer_id_val = row[header_map["customer_id"]]
        if customer_id_val is None:
            continue

        customer_id = int(customer_id_val)
        if customer_id not in customer_ids:
            continue

        loans.append(
            Loan(
                loan_id=int(row[header_map["loan_id"]]),
                customer_id=customer_id,
                loan_amount=float(row[header_map["loan_amount"]]),
                tenure=int(row[header_map["tenure"]]),
                interest_rate=float(row[header_map["interest_rate"]]),
                monthly_repayment=float(row[header_map["monthly_payment"]]),
                emis_paid_on_time=int(row[header_map["emis_paid_on_time"]]),
                start_date=_parse_excel_date(row[header_map["date_of_approval"]]),
                end_date=_parse_excel_date(row[header_map["end_date"]]),
            )
        )

    with transaction.atomic():
        Loan.objects.bulk_create(loans, ignore_conflicts=True)

    return f"Ingested {len(loans)} loans"


@shared_task
def ingest_initial_data() -> str:
    customer_result = ingest_customer_data()
    loan_result = ingest_loan_data()
    reset_pk_sequences_after_explicit_inserts()
    return f"{customer_result}; {loan_result}"


@worker_ready.connect
def trigger_ingestion(sender, **kwargs):  # type: ignore[no-untyped-def]
    ingest_initial_data.delay()
