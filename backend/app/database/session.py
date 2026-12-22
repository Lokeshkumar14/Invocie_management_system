import os
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

from sqlalchemy import event

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./invoice.db")

# If sqlite, use check_same_thread=False and 30s lock timeout for multi-user concurrency
connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False, "timeout": 30.0}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args
)

if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def add_missing_invoice_columns():
    """Apply the small backwards-compatible invoice upgrade for existing installs.

    This project intentionally supports a simple SQLite setup without a separate
    migration command. New databases get these fields through SQLAlchemy's model;
    existing databases receive the nullable columns on application startup.
    """
    expected_columns = {
        "invoice_type": "VARCHAR DEFAULT 'tax_invoice'",
        "challan_number": "VARCHAR",
        "job_work_reference": "VARCHAR",
        "job_work_description": "TEXT",
        "round_off": "FLOAT DEFAULT 0.0",
        "paid_amount": "FLOAT DEFAULT 0.0",
        "balance_due": "FLOAT",
    }
    inspector = inspect(engine)
    if "invoices" not in inspector.get_table_names():
        return
    existing_columns = {column["name"] for column in inspector.get_columns("invoices")}
    with engine.begin() as connection:
        for name, sql_type in expected_columns.items():
            if name not in existing_columns:
                connection.execute(text(f"ALTER TABLE invoices ADD COLUMN {name} {sql_type}"))

        # Backfill paid_amount / balance_due for existing invoices added before payments existed.
        # Uses standard ANSI SQL so it works on both SQLite and PostgreSQL.
        connection.execute(text(
            "UPDATE invoices SET paid_amount = COALESCE(grand_total, 0.0), balance_due = 0.0 "
            "WHERE lower(COALESCE(status, '')) = 'paid' AND (balance_due IS NULL OR COALESCE(paid_amount, 0.0) = 0.0)"
        ))
        connection.execute(text(
            "UPDATE invoices SET paid_amount = 0.0, balance_due = 0.0 "
            "WHERE lower(COALESCE(status, '')) = 'cancelled' AND balance_due IS NULL"
        ))
        connection.execute(text(
            "UPDATE invoices SET paid_amount = COALESCE(paid_amount, 0.0), "
            "balance_due = CASE "
            "WHEN (COALESCE(grand_total, 0.0) - COALESCE(paid_amount, 0.0)) > 0.0 "
            "THEN COALESCE(grand_total, 0.0) - COALESCE(paid_amount, 0.0) "
            "ELSE 0.0 END "
            "WHERE lower(COALESCE(status, '')) NOT IN ('paid', 'cancelled') AND balance_due IS NULL"
        ))

    item_columns = {
        "dc_number": "VARCHAR",
        "dc_date": "DATE",
        "dia": "VARCHAR",
        "rolls": "FLOAT",
        "gauge": "VARCHAR",
        "yarn_count": "VARCHAR",
        "loop_length": "VARCHAR",
    }
    inspector = inspect(engine)
    existing_item_columns = {column["name"] for column in inspector.get_columns("invoice_items")}
    with engine.begin() as connection:
        for name, sql_type in item_columns.items():
            if name not in existing_item_columns:
                connection.execute(text(f"ALTER TABLE invoice_items ADD COLUMN {name} {sql_type}"))

    # --- company_details table: add `state` and `branch` columns if missing ----------------
    if "company_details" in inspector.get_table_names():
        existing_company_cols = {col["name"] for col in inspector.get_columns("company_details")}
        with engine.begin() as connection:
            if "state" not in existing_company_cols:
                connection.execute(text("ALTER TABLE company_details ADD COLUMN state VARCHAR"))
            if "branch" not in existing_company_cols:
                connection.execute(text("ALTER TABLE company_details ADD COLUMN branch VARCHAR"))
            if "declaration" not in existing_company_cols:
                connection.execute(text("ALTER TABLE company_details ADD COLUMN declaration TEXT"))

    # --- products table: add `gauge` and `yarn_count` if missing ----------------
    if "products" in inspector.get_table_names():
        existing_product_cols = {col["name"] for col in inspector.get_columns("products")}
        with engine.begin() as connection:
            if "gauge" not in existing_product_cols:
                connection.execute(text("ALTER TABLE products ADD COLUMN gauge VARCHAR"))
            if "yarn_count" not in existing_product_cols:
                connection.execute(text("ALTER TABLE products ADD COLUMN yarn_count VARCHAR"))
            if "loop_length" not in existing_product_cols:
                connection.execute(text("ALTER TABLE products ADD COLUMN loop_length VARCHAR"))

    # --- quotations table: add `customer_name`, `customer_address`, `customer_gst` if missing ---
    if "quotations" in inspector.get_table_names():
        existing_quotation_cols = {col["name"] for col in inspector.get_columns("quotations")}
        with engine.begin() as connection:
            if "customer_name" not in existing_quotation_cols:
                connection.execute(text("ALTER TABLE quotations ADD COLUMN customer_name VARCHAR"))
            if "customer_address" not in existing_quotation_cols:
                connection.execute(text("ALTER TABLE quotations ADD COLUMN customer_address TEXT"))
            if "customer_gst" not in existing_quotation_cols:
                connection.execute(text("ALTER TABLE quotations ADD COLUMN customer_gst VARCHAR"))

    # --- quotation_items table: add `product_name` if missing ---
    if "quotation_items" in inspector.get_table_names():
        existing_qitem_cols = {col["name"] for col in inspector.get_columns("quotation_items")}
        with engine.begin() as connection:
            if "product_name" not in existing_qitem_cols:
                connection.execute(text("ALTER TABLE quotation_items ADD COLUMN product_name VARCHAR"))

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
