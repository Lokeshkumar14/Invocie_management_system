import re
from datetime import date
from typing import List, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, asc, func
from sqlalchemy.orm import Session, joinedload

from app.auth import security
from app.database.session import get_db
from app.models import models
from app.schemas import schemas

router = APIRouter(prefix="/payments", tags=["payments"])

EPS = 0.01
VALID_PAYMENT_MODES = {"cash", "upi", "neft_rtgs", "bank_transfer", "cheque", "other"}


def _round2(val: float) -> float:
    return round(float(val or 0.0), 2)


def generate_next_receipt_number(db: Session, payment_date: date) -> str:
    prefix = "PAY"
    year = payment_date.year

    seq_record = db.query(models.PaymentSequence).filter(
        models.PaymentSequence.prefix == prefix,
        models.PaymentSequence.year == year,
    ).first()

    existing_receipts = db.query(models.Payment.receipt_number).all()
    max_db_seq = 0
    pattern = re.compile(rf"^{re.escape(prefix)}-{year}-(\d+)$", re.IGNORECASE)
    for (rec_num,) in existing_receipts:
        if rec_num:
            match = pattern.match(rec_num.strip())
            if match:
                try:
                    num = int(match.group(1))
                    if num > max_db_seq:
                        max_db_seq = num
                except ValueError:
                    pass

    current_last = seq_record.last_seq if seq_record else 0
    next_seq = max(current_last, max_db_seq) + 1

    while True:
        candidate = f"{prefix}-{year}-{next_seq:04d}"
        exists = db.query(models.Payment).filter(models.Payment.receipt_number == candidate).first()
        if not exists:
            break
        next_seq += 1

    if seq_record:
        seq_record.last_seq = max(seq_record.last_seq, next_seq)
    else:
        db.add(models.PaymentSequence(prefix=prefix, year=year, last_seq=next_seq))
    db.flush()
    return candidate


def recalculate_invoice_payment_state(
    db: Session,
    invoice: models.Invoice,
    preserve_manual_paid: bool = False,
) -> models.Invoice:
    """Recompute paid_amount, balance_due, and status from PaymentAllocation rows."""
    if (invoice.status or "").lower() == "cancelled":
        invoice.paid_amount = 0.0
        invoice.balance_due = 0.0
        return invoice

    grand_total = _round2(invoice.grand_total)
    total_allocated = db.query(func.coalesce(func.sum(models.PaymentAllocation.allocated_amount), 0.0)).filter(
        models.PaymentAllocation.invoice_id == invoice.id
    ).scalar() or 0.0
    total_allocated = _round2(total_allocated)

    if preserve_manual_paid and total_allocated <= EPS and (invoice.status or "").lower() == "paid":
        invoice.paid_amount = grand_total
        invoice.balance_due = 0.0
        return invoice

    paid = _round2(min(max(0.0, total_allocated), grand_total))
    balance = _round2(max(0.0, grand_total - paid))

    if grand_total > 0 and balance <= EPS:
        invoice.paid_amount = grand_total
        invoice.balance_due = 0.0
        invoice.status = "paid"
    elif paid > EPS:
        invoice.paid_amount = paid
        invoice.balance_due = balance
        invoice.status = "partially_paid"
    else:
        invoice.paid_amount = 0.0
        invoice.balance_due = grand_total
        invoice.status = "unpaid"

    return invoice


def _get_invoice_paid_and_balance(inv: models.Invoice) -> Tuple[float, float]:
    if (inv.status or "").lower() == "cancelled":
        return 0.0, 0.0
    grand_total = _round2(inv.grand_total)
    if (inv.status or "").lower() == "paid" and _round2(inv.balance_due if inv.balance_due is not None else 0.0) <= EPS:
        return grand_total, 0.0
    paid = _round2(inv.paid_amount if inv.paid_amount is not None else 0.0)
    if inv.balance_due is None:
        balance = _round2(max(0.0, grand_total - paid))
    else:
        balance = _round2(max(0.0, inv.balance_due))
    return paid, balance


def _compute_allocation_plan(
    db: Session,
    customer_id: int,
    total_available: float,
    auto_allocate: bool = True,
    manual_allocations: Optional[List[schemas.PaymentAllocationInput]] = None,
) -> schemas.AllocationPreviewResponse:
    total_available = _round2(total_available)

    open_invoices = (
        db.query(models.Invoice)
        .filter(
            models.Invoice.customer_id == customer_id,
            models.Invoice.status != "cancelled",
        )
        .order_by(asc(models.Invoice.invoice_date), asc(models.Invoice.id))
        .all()
    )

    pending_entries = []
    total_pending_before = 0.0
    for inv in open_invoices:
        paid, balance = _get_invoice_paid_and_balance(inv)
        if balance > EPS and (inv.status or "").lower() != "paid":
            pending_entries.append((inv, paid, balance))
            total_pending_before += balance
    total_pending_before = _round2(total_pending_before)

    plan_items: List[schemas.AllocationPreviewItem] = []
    total_allocated = 0.0

    if auto_allocate:
        remaining = total_available
        for inv, paid, balance in pending_entries:
            if remaining <= EPS:
                break
            alloc = _round2(min(remaining, balance))
            if alloc <= EPS:
                continue
            balance_after = _round2(max(0.0, balance - alloc))
            status_after = "paid" if balance_after <= EPS else "partially_paid"
            plan_items.append(
                schemas.AllocationPreviewItem(
                    invoice_id=inv.id,
                    invoice_number=inv.invoice_number,
                    invoice_date=inv.invoice_date,
                    grand_total=_round2(inv.grand_total),
                    already_paid=paid,
                    balance_before=balance,
                    allocate_amount=alloc,
                    balance_after=balance_after,
                    status_before=inv.status or "unpaid",
                    status_after=status_after,
                )
            )
            remaining = _round2(remaining - alloc)
            total_allocated = _round2(total_allocated + alloc)
    else:
        if not manual_allocations:
            raise HTTPException(status_code=422, detail="Please select at least one invoice for manual allocation.")

        pending_map = {inv.id: (inv, paid, balance) for inv, paid, balance in pending_entries}
        seen_ids = set()
        for entry in manual_allocations:
            alloc = _round2(entry.allocated_amount)
            if alloc <= 0:
                continue
            if entry.invoice_id in seen_ids:
                raise HTTPException(status_code=422, detail=f"Duplicate invoice ID {entry.invoice_id} in allocations.")
            seen_ids.add(entry.invoice_id)

            if entry.invoice_id not in pending_map:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invoice ID {entry.invoice_id} is not an open unpaid invoice for this customer.",
                )
            inv, paid, balance = pending_map[entry.invoice_id]
            if alloc > balance + EPS:
                raise HTTPException(
                    status_code=422,
                    detail=f"Allocated amount ({alloc}) exceeds pending balance ({balance}) for {inv.invoice_number}.",
                )
            alloc = _round2(min(alloc, balance))
            balance_after = _round2(max(0.0, balance - alloc))
            status_after = "paid" if balance_after <= EPS else "partially_paid"
            plan_items.append(
                schemas.AllocationPreviewItem(
                    invoice_id=inv.id,
                    invoice_number=inv.invoice_number,
                    invoice_date=inv.invoice_date,
                    grand_total=_round2(inv.grand_total),
                    already_paid=paid,
                    balance_before=balance,
                    allocate_amount=alloc,
                    balance_after=balance_after,
                    status_before=inv.status or "unpaid",
                    status_after=status_after,
                )
            )
            total_allocated = _round2(total_allocated + alloc)

        if total_allocated > total_available + EPS:
            raise HTTPException(
                status_code=422,
                detail=f"Total allocated ({total_allocated}) exceeds payment total ({total_available}).",
            )

    remaining_pending = _round2(max(0.0, total_pending_before - total_allocated))
    advance_credit = _round2(max(0.0, total_available - total_allocated))

    return schemas.AllocationPreviewResponse(
        total_available=total_available,
        total_pending_before=total_pending_before,
        total_allocated=total_allocated,
        remaining_pending=remaining_pending,
        advance_credit=advance_credit,
        items=plan_items,
    )


def _serialize_payment(payment: models.Payment) -> schemas.PaymentResponse:
    allocs = []
    for a in payment.allocations:
        inv = a.invoice
        allocs.append(
            schemas.PaymentAllocationResponse(
                id=a.id,
                payment_id=a.payment_id,
                invoice_id=a.invoice_id,
                allocated_amount=_round2(a.allocated_amount),
                invoice_number=inv.invoice_number if inv else None,
                invoice_date=inv.invoice_date if inv else None,
                invoice_grand_total=_round2(inv.grand_total) if inv else None,
                invoice_status=inv.status if inv else None,
                invoice_balance_due=_round2(inv.balance_due or 0.0) if inv else None,
            )
        )
    total_settled = _round2((payment.amount or 0.0) + (payment.tds_amount or 0.0) + (payment.discount_amount or 0.0))
    return schemas.PaymentResponse(
        id=payment.id,
        receipt_number=payment.receipt_number,
        customer_id=payment.customer_id,
        customer_name=payment.customer.company_name if payment.customer else None,
        amount=_round2(payment.amount),
        tds_amount=_round2(payment.tds_amount or 0.0),
        discount_amount=_round2(payment.discount_amount or 0.0),
        total_settled=total_settled,
        unallocated_amount=_round2(payment.unallocated_amount or 0.0),
        payment_date=payment.payment_date,
        payment_mode=payment.payment_mode or "upi",
        reference_no=payment.reference_no,
        notes=payment.notes,
        created_at=payment.created_at,
        allocations=allocs,
    )


def _build_customer_summary(
    customer: models.Customer,
    invoices: List[models.Invoice],
    payments: List[models.Payment],
    today: date,
) -> schemas.CustomerPaymentSummary:
    active_invoices = [inv for inv in invoices if (inv.status or "").lower() != "cancelled"]

    paid_count = 0
    partial_count = 0
    unpaid_count = 0
    total_billed = 0.0
    total_paid = 0.0
    pending_amount = 0.0
    oldest_unpaid_date: Optional[date] = None

    for inv in active_invoices:
        st = (inv.status or "unpaid").lower()
        gt = _round2(inv.grand_total)
        paid, bal = _get_invoice_paid_and_balance(inv)
        total_billed += gt
        total_paid += paid
        pending_amount += bal

        if st == "paid" or bal <= EPS:
            paid_count += 1
        elif st == "partially_paid" or paid > EPS:
            partial_count += 1
            if oldest_unpaid_date is None or inv.invoice_date < oldest_unpaid_date:
                oldest_unpaid_date = inv.invoice_date
        else:
            unpaid_count += 1
            if oldest_unpaid_date is None or inv.invoice_date < oldest_unpaid_date:
                oldest_unpaid_date = inv.invoice_date

    advance_credit = _round2(sum((p.unallocated_amount or 0.0) for p in payments))
    last_payment_date = max((p.payment_date for p in payments), default=None)
    days_outstanding = (today - oldest_unpaid_date).days if oldest_unpaid_date and pending_amount > EPS else 0

    return schemas.CustomerPaymentSummary(
        customer_id=customer.id,
        company_name=customer.company_name,
        contact_person=customer.contact_person,
        mobile=customer.mobile,
        email=customer.email,
        gst_number=customer.gst_number,
        total_invoices=len(active_invoices),
        paid_invoices=paid_count,
        partial_invoices=partial_count,
        unpaid_invoices=unpaid_count,
        total_billed=_round2(total_billed),
        total_paid=_round2(total_paid),
        pending_amount=_round2(pending_amount),
        advance_credit=advance_credit,
        last_payment_date=last_payment_date,
        oldest_unpaid_date=oldest_unpaid_date,
        days_outstanding=max(0, days_outstanding),
    )


@router.get("/stats", response_model=schemas.PaymentStats)
def get_payment_stats(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user),
):
    today = date.today()
    start_of_month = today.replace(day=1)

    invoices = db.query(models.Invoice).filter(models.Invoice.status != "cancelled").all()
    payments = db.query(models.Payment).all()

    total_billed = 0.0
    total_collected = 0.0
    total_pending = 0.0
    paid_count = 0
    partial_count = 0
    unpaid_count = 0
    aging_0_30 = 0.0
    aging_31_60 = 0.0
    aging_60_plus = 0.0

    cust_map = {}
    for inv in invoices:
        gt = _round2(inv.grand_total)
        paid, bal = _get_invoice_paid_and_balance(inv)
        st = (inv.status or "unpaid").lower()

        total_billed += gt
        total_collected += paid
        total_pending += bal

        c_entry = cust_map.setdefault(inv.customer_id, {"pending": 0.0, "partial": 0})
        c_entry["pending"] += bal

        if st == "paid" or bal <= EPS:
            paid_count += 1
        elif st == "partially_paid" or paid > EPS:
            partial_count += 1
            c_entry["partial"] += 1
        else:
            unpaid_count += 1

        if bal > EPS:
            age = max(0, (today - inv.invoice_date).days)
            if age <= 30:
                aging_0_30 += bal
            elif age <= 60:
                aging_31_60 += bal
            else:
                aging_60_plus += bal

    collected_today = _round2(
        sum((p.amount or 0.0) for p in payments if p.payment_date == today)
    )
    collected_this_month = _round2(
        sum((p.amount or 0.0) for p in payments if p.payment_date >= start_of_month)
    )
    total_advance_credit = _round2(sum((p.unallocated_amount or 0.0) for p in payments))

    active_customers = len(cust_map)
    pending_customers = sum(1 for v in cust_map.values() if _round2(v["pending"]) > EPS)
    partial_customers = sum(1 for v in cust_map.values() if v["partial"] > 0)
    settled_customers = active_customers - pending_customers
    collection_rate = round((total_collected / total_billed) * 100.0, 1) if total_billed > 0 else 0.0

    return schemas.PaymentStats(
        total_billed=_round2(total_billed),
        total_collected=_round2(total_collected),
        total_pending=_round2(total_pending),
        total_advance_credit=total_advance_credit,
        collected_today=collected_today,
        collected_this_month=collected_this_month,
        collection_rate=collection_rate,
        active_customers_count=active_customers,
        pending_customers_count=pending_customers,
        partial_customers_count=partial_customers,
        settled_customers_count=settled_customers,
        paid_invoices_count=paid_count,
        partial_invoices_count=partial_count,
        unpaid_invoices_count=unpaid_count,
        payments_count=len(payments),
        aging_0_30=_round2(aging_0_30),
        aging_31_60=_round2(aging_31_60),
        aging_60_plus=_round2(aging_60_plus),
    )


@router.get("/customers", response_model=List[schemas.CustomerPaymentSummary])
def get_active_customers_payment_summary(
    filter: str = Query("all", description="all, pending, partial, or settled"),
    search: Optional[str] = Query(None),
    sort: str = Query("pending_desc", description="pending_desc, oldest_due, recent_payment, or name_asc"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user),
):
    today = date.today()
    customers = (
        db.query(models.Customer)
        .options(joinedload(models.Customer.invoices), joinedload(models.Customer.payments))
        .all()
    )

    summaries: List[schemas.CustomerPaymentSummary] = []
    q = (search or "").strip().lower()
    flt = (filter or "all").lower()

    for cust in customers:
        summary = _build_customer_summary(cust, cust.invoices, cust.payments, today)
        # Only active customers with at least 1 non-cancelled invoice
        if summary.total_invoices < 1:
            continue

        if flt == "pending" and summary.pending_amount <= EPS:
            continue
        elif flt == "partial" and summary.partial_invoices == 0:
            continue
        elif flt == "settled" and summary.pending_amount > EPS:
            continue

        if q:
            haystack = " ".join([
                cust.company_name or "",
                cust.contact_person or "",
                cust.mobile or "",
                cust.gst_number or "",
            ]).lower()
            if q not in haystack:
                continue

        summaries.append(summary)

    if sort == "oldest_due":
        summaries.sort(key=lambda s: (s.oldest_unpaid_date is None, s.oldest_unpaid_date or date.max, -s.pending_amount))
    elif sort == "recent_payment":
        summaries.sort(key=lambda s: (s.last_payment_date is None, -(s.last_payment_date.toordinal() if s.last_payment_date else 0), -s.pending_amount))
    elif sort == "name_asc":
        summaries.sort(key=lambda s: s.company_name.lower())
    else:
        summaries.sort(key=lambda s: (-s.pending_amount, -s.days_outstanding, s.company_name.lower()))

    return summaries


@router.get("/customers/{customer_id}", response_model=schemas.CustomerPaymentDetailResponse)
def get_customer_payment_detail(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user),
):
    customer = db.query(models.Customer).filter(models.Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    invoices = (
        db.query(models.Invoice)
        .filter(
            models.Invoice.customer_id == customer_id,
            models.Invoice.status != "cancelled",
        )
        .order_by(asc(models.Invoice.invoice_date), asc(models.Invoice.id))
        .all()
    )
    payments = (
        db.query(models.Payment)
        .options(
            joinedload(models.Payment.customer),
            joinedload(models.Payment.allocations).joinedload(models.PaymentAllocation.invoice),
        )
        .filter(models.Payment.customer_id == customer_id)
        .order_by(desc(models.Payment.payment_date), desc(models.Payment.id))
        .all()
    )

    summary = _build_customer_summary(customer, invoices, payments, date.today())
    return schemas.CustomerPaymentDetailResponse(
        summary=summary,
        invoices=invoices,
        payments=[_serialize_payment(p) for p in payments],
    )


@router.post("/preview", response_model=schemas.AllocationPreviewResponse)
def preview_payment_allocation(
    payload: schemas.AllocationPreviewRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user),
):
    customer = db.query(models.Customer).filter(models.Customer.id == payload.customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    total_available = _round2((payload.amount or 0.0) + (payload.tds_amount or 0.0) + (payload.discount_amount or 0.0))
    if total_available <= 0:
        raise HTTPException(status_code=422, detail="Payment total (amount + TDS + discount) must be greater than zero.")

    return _compute_allocation_plan(
        db=db,
        customer_id=payload.customer_id,
        total_available=total_available,
        auto_allocate=payload.auto_allocate,
        manual_allocations=payload.allocations,
    )


@router.get("", response_model=List[schemas.PaymentResponse])
def list_payments(
    customer_id: Optional[int] = Query(None),
    payment_mode: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user),
):
    query = (
        db.query(models.Payment)
        .options(
            joinedload(models.Payment.customer),
            joinedload(models.Payment.allocations).joinedload(models.PaymentAllocation.invoice),
        )
    )
    if customer_id is not None:
        query = query.filter(models.Payment.customer_id == customer_id)
    if payment_mode and payment_mode.lower() != "all":
        query = query.filter(func.lower(models.Payment.payment_mode) == payment_mode.lower())
    if date_from is not None:
        query = query.filter(models.Payment.payment_date >= date_from)
    if date_to is not None:
        query = query.filter(models.Payment.payment_date <= date_to)

    payments = query.order_by(desc(models.Payment.payment_date), desc(models.Payment.id)).all()

    if search and search.strip():
        q = search.strip().lower()
        filtered = []
        for p in payments:
            haystack = " ".join([
                p.receipt_number or "",
                p.reference_no or "",
                p.notes or "",
                p.customer.company_name if p.customer else "",
            ]).lower()
            if q in haystack:
                filtered.append(p)
        payments = filtered

    return [_serialize_payment(p) for p in payments]


@router.post("", response_model=schemas.PaymentResponse, status_code=status.HTTP_201_CREATED)
def create_payment(
    payload: schemas.PaymentCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user),
):
    customer = db.query(models.Customer).filter(models.Customer.id == payload.customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    mode = (payload.payment_mode or "upi").strip().lower()
    if mode not in VALID_PAYMENT_MODES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid payment mode. Must be one of: {', '.join(sorted(VALID_PAYMENT_MODES))}",
        )

    total_available = _round2((payload.amount or 0.0) + (payload.tds_amount or 0.0) + (payload.discount_amount or 0.0))
    if total_available <= 0:
        raise HTTPException(status_code=422, detail="Payment total (amount + TDS + discount) must be greater than zero.")

    plan = _compute_allocation_plan(
        db=db,
        customer_id=payload.customer_id,
        total_available=total_available,
        auto_allocate=payload.auto_allocate,
        manual_allocations=payload.allocations,
    )

    try:
        receipt_number = generate_next_receipt_number(db, payload.payment_date)
        db_payment = models.Payment(
            receipt_number=receipt_number,
            customer_id=payload.customer_id,
            amount=_round2(payload.amount),
            tds_amount=_round2(payload.tds_amount),
            discount_amount=_round2(payload.discount_amount),
            unallocated_amount=_round2(plan.advance_credit),
            payment_date=payload.payment_date,
            payment_mode=mode,
            reference_no=(payload.reference_no or "").strip() or None,
            notes=(payload.notes or "").strip() or None,
        )
        db.add(db_payment)
        db.flush()

        for item in plan.items:
            if item.allocate_amount <= EPS:
                continue
            alloc = models.PaymentAllocation(
                payment_id=db_payment.id,
                invoice_id=item.invoice_id,
                allocated_amount=_round2(item.allocate_amount),
            )
            db.add(alloc)
            db.flush()

            inv = db.query(models.Invoice).filter(models.Invoice.id == item.invoice_id).first()
            if inv:
                recalculate_invoice_payment_state(db, inv, preserve_manual_paid=False)

        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to record payment: {exc}")

    created = (
        db.query(models.Payment)
        .options(
            joinedload(models.Payment.customer),
            joinedload(models.Payment.allocations).joinedload(models.PaymentAllocation.invoice),
        )
        .filter(models.Payment.id == db_payment.id)
        .first()
    )
    return _serialize_payment(created)


@router.delete("/{payment_id}")
def delete_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user),
):
    payment = (
        db.query(models.Payment)
        .options(joinedload(models.Payment.allocations))
        .filter(models.Payment.id == payment_id)
        .first()
    )
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    affected_invoice_ids = [a.invoice_id for a in payment.allocations]
    try:
        db.delete(payment)
        db.flush()

        for inv_id in set(affected_invoice_ids):
            inv = db.query(models.Invoice).filter(models.Invoice.id == inv_id).first()
            if inv:
                recalculate_invoice_payment_state(db, inv, preserve_manual_paid=False)

        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to reverse payment: {exc}")

    return {"detail": "Payment reversed and invoice balances restored successfully."}
