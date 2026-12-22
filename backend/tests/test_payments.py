import os
import sys
from datetime import date, timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.main import app
from app.database.session import Base, get_db
from app.models import models
from app.auth import security

TEST_DATABASE_URL = "sqlite://"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module", autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    db.add(models.User(
        username="payadmin",
        hashed_password=security.get_password_hash("admin123"),
        role="admin",
    ))
    db.add(models.CompanyDetails(
        company_name="Pay Test Textiles",
        state="Tamil Nadu",
        gst="33AAAAA0000A1Z5",
    ))
    db.commit()
    db.close()
    yield
    engine.dispose()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db_session():
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _auth_headers(client):
    res = client.post("/api/auth/login", data={"username": "payadmin", "password": "admin123"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _create_customer(client, headers, name):
    res = client.post("/api/customers", json={
        "company_name": name,
        "state": "Tamil Nadu",
        "mobile": "9876543210",
    }, headers=headers)
    assert res.status_code == 201
    return res.json()


def _create_product(client, headers, name="Knitting Job Work", gst=0.0):
    res = client.post("/api/products", json={
        "product_name": name,
        "gst_percentage": gst,
        "price": 100.0,
        "unit": "KGs",
    }, headers=headers)
    assert res.status_code == 201
    return res.json()


def _create_invoice(client, headers, customer_id, product_id, inv_no, inv_date, total_amount, status="unpaid"):
    res = client.post("/api/invoice", json={
        "invoice_number": inv_no,
        "invoice_date": inv_date,
        "customer_id": customer_id,
        "invoice_type": "job_work",
        "status": status,
        "items": [{"product_id": product_id, "quantity": 1, "rate": total_amount}],
    }, headers=headers)
    assert res.status_code == 201
    return res.json()


def test_fifo_auto_allocation_paid_and_partially_paid(client):
    headers = _auth_headers(client)
    cust = _create_customer(client, headers, "Sri Murugan Knits")
    _ = _create_customer(client, headers, "Inactive No Invoice Customer")
    prod = _create_product(client, headers, gst=0.0)

    # 3 invoices totaling 65,000 (20k + 20k + 25k)
    inv1 = _create_invoice(client, headers, cust["id"], prod["id"], "JW-P-001", "2026-10-01", 20000.0)
    inv2 = _create_invoice(client, headers, cust["id"], prod["id"], "JW-P-002", "2026-10-05", 20000.0)
    inv3 = _create_invoice(client, headers, cust["id"], prod["id"], "JW-P-003", "2026-10-10", 25000.0)
    # Cancelled invoice should be ignored
    _create_invoice(client, headers, cust["id"], prod["id"], "JW-P-CAN", "2026-10-11", 5000.0, status="cancelled")

    # Preview 50,000 payment (must NOT mutate DB)
    preview = client.post("/api/payments/preview", json={
        "customer_id": cust["id"],
        "amount": 50000.0,
        "auto_allocate": True,
    }, headers=headers)
    assert preview.status_code == 200
    pv = preview.json()
    assert pv["total_pending_before"] == 65000.0
    assert pv["total_allocated"] == 50000.0
    assert pv["remaining_pending"] == 15000.0
    assert pv["advance_credit"] == 0.0
    assert [i["status_after"] for i in pv["items"]] == ["paid", "paid", "partially_paid"]
    assert [i["allocate_amount"] for i in pv["items"]] == [20000.0, 20000.0, 10000.0]

    # DB should still be untouched after preview
    assert client.get(f"/api/invoice/{inv1['id']}", headers=headers).json()["status"] == "unpaid"

    # Record actual 50,000 payment
    pay_res = client.post("/api/payments", json={
        "customer_id": cust["id"],
        "amount": 50000.0,
        "payment_date": date.today().isoformat(),
        "payment_mode": "upi",
        "reference_no": "UTR123456",
        "notes": "Part settlement",
        "auto_allocate": True,
    }, headers=headers)
    assert pay_res.status_code == 201
    payment = pay_res.json()
    assert payment["receipt_number"].startswith("PAY-")
    assert payment["unallocated_amount"] == 0.0
    assert len(payment["allocations"]) == 3

    # Verify invoice states
    r1 = client.get(f"/api/invoice/{inv1['id']}", headers=headers).json()
    r2 = client.get(f"/api/invoice/{inv2['id']}", headers=headers).json()
    r3 = client.get(f"/api/invoice/{inv3['id']}", headers=headers).json()
    assert r1["status"] == "paid" and r1["paid_amount"] == 20000.0 and r1["balance_due"] == 0.0
    assert r2["status"] == "paid" and r2["paid_amount"] == 20000.0 and r2["balance_due"] == 0.0
    assert r3["status"] == "partially_paid" and r3["paid_amount"] == 10000.0 and r3["balance_due"] == 15000.0

    # Active customer filter: only customers with >=1 non-cancelled invoice appear
    active = client.get("/api/payments/customers?filter=all", headers=headers).json()
    assert len(active) == 1
    assert active[0]["customer_id"] == cust["id"]
    assert active[0]["total_invoices"] == 3
    assert active[0]["paid_invoices"] == 2
    assert active[0]["partial_invoices"] == 1
    assert active[0]["unpaid_invoices"] == 0
    assert active[0]["pending_amount"] == 15000.0

    # Partial filter includes this customer; settled filter excludes
    assert len(client.get("/api/payments/customers?filter=partial", headers=headers).json()) == 1
    assert len(client.get("/api/payments/customers?filter=settled", headers=headers).json()) == 0

    # Stats & Dashboard stats consistency
    stats = client.get("/api/payments/stats", headers=headers).json()
    assert stats["total_billed"] == 65000.0
    assert stats["total_collected"] == 50000.0
    assert stats["total_pending"] == 15000.0
    assert stats["paid_invoices_count"] == 2
    assert stats["partial_invoices_count"] == 1
    assert stats["unpaid_invoices_count"] == 0
    assert stats["active_customers_count"] == 1
    assert stats["pending_customers_count"] == 1

    dash = client.get("/api/reports/dashboard-stats", headers=headers).json()
    assert dash["paid_amount"] == 50000.0
    assert dash["unpaid_amount"] == 15000.0
    assert dash["partial_count"] == 1

    # Reverse/delete payment restores everything to unpaid
    del_res = client.delete(f"/api/payments/{payment['id']}", headers=headers)
    assert del_res.status_code == 200
    for inv_id, expected_total in [(inv1["id"], 20000.0), (inv2["id"], 20000.0), (inv3["id"], 25000.0)]:
        inv = client.get(f"/api/invoice/{inv_id}", headers=headers).json()
        assert inv["status"] == "unpaid"
        assert inv["paid_amount"] == 0.0
        assert inv["balance_due"] == expected_total


def test_overpayment_advance_credit_and_tds_settlement(client):
    headers = _auth_headers(client)
    cust = _create_customer(client, headers, "Kaveri Tex")
    prod = _create_product(client, headers, gst=0.0)
    inv = _create_invoice(client, headers, cust["id"], prod["id"], "JW-ADV-001", date.today().isoformat(), 10000.0)

    # Pay 9800 + TDS 200 -> fully settled
    res = client.post("/api/payments", json={
        "customer_id": cust["id"],
        "amount": 9800.0,
        "tds_amount": 200.0,
        "payment_date": date.today().isoformat(),
        "payment_mode": "neft_rtgs",
    }, headers=headers)
    assert res.status_code == 201
    assert res.json()["total_settled"] == 10000.0
    assert client.get(f"/api/invoice/{inv['id']}", headers=headers).json()["status"] == "paid"
    assert len(client.get("/api/payments/customers?filter=settled", headers=headers).json()) == 1

    # Overpayment on new invoice creates advance credit
    inv2 = _create_invoice(client, headers, cust["id"], prod["id"], "JW-ADV-002", date.today().isoformat(), 5000.0)
    res2 = client.post("/api/payments", json={
        "customer_id": cust["id"],
        "amount": 8000.0,
        "payment_date": date.today().isoformat(),
        "payment_mode": "bank_transfer",
    }, headers=headers)
    assert res2.status_code == 201
    assert res2.json()["unallocated_amount"] == 3000.0
    assert client.get(f"/api/invoice/{inv2['id']}", headers=headers).json()["status"] == "paid"

    detail = client.get(f"/api/payments/customers/{cust['id']}", headers=headers).json()
    assert detail["summary"]["pending_amount"] == 0.0
    assert detail["summary"]["advance_credit"] == 3000.0


def test_manual_allocation_targets_specific_invoice(client):
    headers = _auth_headers(client)
    cust = _create_customer(client, headers, "Manual Alloc Mills")
    prod = _create_product(client, headers, gst=0.0)
    inv_old = _create_invoice(
        client, headers, cust["id"], prod["id"], "JW-M-001",
        (date.today() - timedelta(days=45)).isoformat(), 15000.0
    )
    inv_new = _create_invoice(
        client, headers, cust["id"], prod["id"], "JW-M-002",
        date.today().isoformat(), 12000.0
    )

    # Manually allocate only to newer invoice
    res = client.post("/api/payments", json={
        "customer_id": cust["id"],
        "amount": 12000.0,
        "payment_date": date.today().isoformat(),
        "payment_mode": "cheque",
        "reference_no": "CHQ-7788",
        "auto_allocate": False,
        "allocations": [{"invoice_id": inv_new["id"], "allocated_amount": 12000.0}],
    }, headers=headers)
    assert res.status_code == 201
    assert client.get(f"/api/invoice/{inv_old['id']}", headers=headers).json()["status"] == "unpaid"
    assert client.get(f"/api/invoice/{inv_new['id']}", headers=headers).json()["status"] == "paid"

    stats = client.get("/api/payments/stats", headers=headers).json()
    assert stats["aging_31_60"] == 15000.0


def test_migration_backfills_legacy_invoices_idempotently(tmp_path):
    """Simulate an existing production DB before paid_amount/balance_due existed."""
    from sqlalchemy import text, inspect
    import app.database.session as db_session_mod

    legacy_db = tmp_path / "legacy_prod.db"
    legacy_engine = create_engine(f"sqlite:///{legacy_db}", connect_args={"check_same_thread": False})
    with legacy_engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE invoices ("
            "id INTEGER PRIMARY KEY, invoice_number VARCHAR, invoice_date DATE, "
            "customer_id INTEGER, grand_total FLOAT, status VARCHAR)"
        ))
        conn.execute(text(
            "CREATE TABLE invoice_items (id INTEGER PRIMARY KEY, invoice_id INTEGER)"
        ))
        conn.execute(text(
            "INSERT INTO invoices (id, invoice_number, invoice_date, customer_id, grand_total, status) VALUES "
            "(1, 'JW-OLD-1', '2026-01-01', 1, 25000.0, 'paid'),"
            "(2, 'JW-OLD-2', '2026-02-01', 1, 40000.0, 'unpaid'),"
            "(3, 'JW-OLD-3', '2026-03-01', 1, 10000.0, 'cancelled')"
        ))

    orig_engine = db_session_mod.engine
    try:
        db_session_mod.engine = legacy_engine
        db_session_mod.add_missing_invoice_columns()

        cols = {c["name"] for c in inspect(legacy_engine).get_columns("invoices")}
        assert "paid_amount" in cols and "balance_due" in cols

        with legacy_engine.connect() as conn:
            rows = {r[0]: (r[1], r[2], r[3]) for r in conn.execute(
                text("SELECT id, status, paid_amount, balance_due FROM invoices ORDER BY id")
            )}
        assert rows[1] == ("paid", 25000.0, 0.0)
        assert rows[2] == ("unpaid", 0.0, 40000.0)
        assert rows[3] == ("cancelled", 0.0, 0.0)

        # Simulate a partial payment recorded after migration, then re-run migration
        with legacy_engine.begin() as conn:
            conn.execute(text(
                "UPDATE invoices SET status = 'partially_paid', paid_amount = 15000.0, balance_due = 25000.0 WHERE id = 2"
            ))
        db_session_mod.add_missing_invoice_columns()
        with legacy_engine.connect() as conn:
            row2 = conn.execute(
                text("SELECT status, paid_amount, balance_due FROM invoices WHERE id = 2")
            ).fetchone()
        assert tuple(row2) == ("partially_paid", 15000.0, 25000.0)
    finally:
        db_session_mod.engine = orig_engine
        legacy_engine.dispose()


def test_invoice_search_by_date_string(client):
    headers = _auth_headers(client)
    cust = _create_customer(client, headers, "Date Search Client")
    prod = _create_product(client, headers, gst=0.0)
    _create_invoice(client, headers, cust["id"], prod["id"], "JW-DS-001", "2026-11-15", 5000.0)

    res = client.get("/api/invoice?search=2026-11", headers=headers)
    assert res.status_code == 200
    assert any(i["invoice_number"] == "JW-DS-001" for i in res.json())
