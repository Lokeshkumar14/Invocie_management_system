import re
from typing import List, Optional
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import desc, text, func, or_, cast, String
from decimal import Decimal, ROUND_HALF_UP
from app.database.session import get_db
from app.models import models
from app.schemas import schemas
from app.auth import security
from app.utils.number_to_words import num_to_words
from app.pdf.pdf_service import generate_invoice_pdf

router = APIRouter(prefix="/invoice", tags=["invoices"])

def generate_next_invoice_number(db: Session, invoice_type: str, invoice_date: date) -> str:
    prefix = "JWI" if invoice_type == "job_work" else "INV"
    year = invoice_date.year

    # 1. Fetch existing sequence tracking record
    seq_record = db.query(models.InvoiceSequence).filter(
        models.InvoiceSequence.prefix == prefix,
        models.InvoiceSequence.year == year
    ).first()

    # 2. Check all existing invoices in the DB to find the highest sequence ever used
    # Supports both standard JWI/INV prefixes and historical JW prefixes
    existing_invoices = db.query(models.Invoice.invoice_number).filter(
        models.Invoice.invoice_type == invoice_type
    ).all()

    max_db_seq = 0
    pattern = re.compile(rf"^(?:{re.escape(prefix)}|JW)-{year}-(\d+)$", re.IGNORECASE)
    for (inv_num,) in existing_invoices:
        if inv_num:
            match = pattern.match(inv_num.strip())
            if match:
                try:
                    num = int(match.group(1))
                    if num > max_db_seq:
                        max_db_seq = num
                except ValueError:
                    pass

    # 3. Next sequence must be strictly higher than both the sequence tracker and any existing invoice
    # NEVER reuse or backfill deleted invoice numbers
    current_last = seq_record.last_seq if seq_record else 0
    next_seq = max(current_last, max_db_seq) + 1

    # 4. Guarantee candidate is unique
    while True:
        candidate = f"{prefix}-{year}-{next_seq:04d}"
        existing = db.query(models.Invoice).filter(models.Invoice.invoice_number == candidate).first()
        if not existing:
            break
        next_seq += 1

    # 5. Persist the updated sequence record so deletions never drop the counter
    if seq_record:
        seq_record.last_seq = max(seq_record.last_seq, next_seq)
    else:
        seq_record = models.InvoiceSequence(prefix=prefix, year=year, last_seq=next_seq)
        db.add(seq_record)
    db.commit()

    return candidate

def get_company_details(db: Session) -> models.CompanyDetails:
    # Get the first record of company details
    company = db.query(models.CompanyDetails).first()
    if not company:
        # Return a temporary mock object to avoid crashes, or create default
        default_company = models.CompanyDetails(
            company_name="Vibrant Textiles",
            address="456, GIDC Industrial Estate, Surat, Gujarat - 395006",
            gst="24AAAAA0000A1Z5",
            pan="ABCDE1234F",
            state="Gujarat",
            bank_name="State Bank of India",
            account_number="30001234567",
            ifsc="SBIN0001234",
            logo=""
        )
        db.add(default_company)
        db.commit()
        db.refresh(default_company)
        return default_company
    return company

@router.get("", response_model=List[schemas.InvoiceResponse])
def read_invoices(
    invoice_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    query = db.query(models.Invoice)
    if invoice_type:
        query = query.filter(func.lower(models.Invoice.invoice_type) == invoice_type.lower())
    if status:
        query = query.filter(func.lower(models.Invoice.status) == status.lower())
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.join(models.Customer).filter(
            or_(
                models.Invoice.invoice_number.ilike(pattern),
                models.Customer.company_name.ilike(pattern),
                cast(models.Invoice.invoice_date, String).like(pattern),
            )
        )
    # Retrieve invoices ordered by date and ID descending
    return query.order_by(desc(models.Invoice.invoice_date), desc(models.Invoice.id)).all()

@router.get("/{invoice_id}", response_model=schemas.InvoiceResponse)
def read_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    invoice = db.query(models.Invoice).filter(models.Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return invoice

@router.post("", response_model=schemas.InvoiceResponse, status_code=status.HTTP_201_CREATED)
def create_invoice(
    invoice_data: schemas.InvoiceCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    invoice_type = (invoice_data.invoice_type or "tax_invoice").lower()
    if invoice_type not in {"tax_invoice", "job_work"}:
        raise HTTPException(status_code=422, detail="Invoice type must be tax_invoice or job_work")

    # 1. Fetch Customer
    customer = db.query(models.Customer).filter(models.Customer.id == invoice_data.customer_id).first()
    if not customer:
        raise HTTPException(status_code=400, detail="Customer not found")
        
    # 2. Fetch Company Details to compare states
    company = get_company_details(db)
    
    # Compare states to determine intrastate (CGST+SGST) vs interstate (IGST)
    company_state = (company.state or "").strip().lower()
    customer_state = (customer.state or "").strip().lower()
    is_same_state = bool(company_state and customer_state and company_state == customer_state)
    
    # 3. Handle Auto Invoice Number
    invoice_num = invoice_data.invoice_number
    if not invoice_num or invoice_num.upper() == "AUTO":
        invoice_num = generate_next_invoice_number(db, invoice_type, invoice_data.invoice_date)

    # Verify invoice number is unique
    existing_inv = db.query(models.Invoice).filter(models.Invoice.invoice_number == invoice_num).first()
    if existing_inv:
        raise HTTPException(status_code=400, detail=f"Invoice number '{invoice_num}' already exists")

    # 4. Create Invoice instance skeleton
    db_invoice = models.Invoice(
        invoice_number=invoice_num,
        invoice_date=invoice_data.invoice_date,
        customer_id=invoice_data.customer_id,
        invoice_type=invoice_type,
        transport=invoice_data.transport,
        sale_order=invoice_data.sale_order,
        payment_terms=invoice_data.payment_terms,
        challan_number=invoice_data.challan_number,
        job_work_reference=invoice_data.job_work_reference,
        job_work_description=invoice_data.job_work_description,
        remarks=invoice_data.remarks,
        status=invoice_data.status or "unpaid",
        subtotal=0.0,
        cgst=0.0,
        sgst=0.0,
        igst=0.0,
        round_off=0.0,
        grand_total=0.0,
        amount_words=""
    )
    
    # Save skeleton to get ID
    db.add(db_invoice)
    db.commit()
    db.refresh(db_invoice)

    # 5. Populate and Calculate items
    subtotal = 0.0
    total_gst = 0.0
    
    for item_data in invoice_data.items:
        product = db.query(models.Product).filter(models.Product.id == item_data.product_id).first()
        if not product:
            # Delete skeleton to clean up
            db.delete(db_invoice)
            db.commit()
            raise HTTPException(status_code=400, detail=f"Product with ID {item_data.product_id} not found")
            
        qty = item_data.quantity
        rate = item_data.rate
        basic_amount = qty * rate
        
        # Calculate GST amount for this product item
        gst_percent = product.gst_percentage or 0.0
        item_gst = basic_amount * (gst_percent / 100.0)
        
        db_item = models.InvoiceItem(
            invoice_id=db_invoice.id,
            product_id=item_data.product_id,
            quantity=qty,
            rate=rate,
            dc_number=item_data.dc_number,
            dc_date=item_data.dc_date,
            dia=item_data.dia,
            rolls=item_data.rolls,
            gst=item_gst,
            amount=basic_amount
        )
        db.add(db_item)
        
        subtotal += basic_amount
        total_gst += item_gst

    # 6. Apply GST Engine logic
    if is_same_state:
        cgst = total_gst / 2.0
        sgst = total_gst / 2.0
        igst = 0.0
    else:
        cgst = 0.0
        sgst = 0.0
        igst = total_gst

    taxable_total = subtotal + cgst + sgst + igst
    # Indian invoices conventionally round the payable amount to the nearest rupee.
    # ROUND_HALF_UP avoids Python's banker's rounding at exactly 50 paise.
    grand_total = float(Decimal(str(taxable_total)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    round_off = grand_total - taxable_total
    amount_words = num_to_words(grand_total)

    # Update Invoice tallies
    db_invoice.subtotal = round(subtotal, 2)
    db_invoice.cgst = round(cgst, 2)
    db_invoice.sgst = round(sgst, 2)
    db_invoice.igst = round(igst, 2)
    db_invoice.round_off = round(round_off, 2)
    db_invoice.grand_total = grand_total
    db_invoice.amount_words = amount_words
    inv_status = (db_invoice.status or "unpaid").lower()
    if inv_status == "paid":
        db_invoice.paid_amount = grand_total
        db_invoice.balance_due = 0.0
    elif inv_status == "cancelled":
        db_invoice.paid_amount = 0.0
        db_invoice.balance_due = 0.0
    else:
        db_invoice.paid_amount = 0.0
        db_invoice.balance_due = grand_total

    db.commit()
    db.refresh(db_invoice)
    return db_invoice

@router.put("/{invoice_id}", response_model=schemas.InvoiceResponse)
def update_invoice(
    invoice_id: int,
    invoice_data: schemas.InvoiceUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    db_invoice = db.query(models.Invoice).filter(models.Invoice.id == invoice_id).first()
    if not db_invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")

    if invoice_data.invoice_type is not None:
        inv_type = invoice_data.invoice_type.lower()
        if inv_type not in {"tax_invoice", "job_work"}:
            raise HTTPException(status_code=422, detail="Invoice type must be tax_invoice or job_work")
        db_invoice.invoice_type = inv_type

    if invoice_data.invoice_number is not None and invoice_data.invoice_number != db_invoice.invoice_number:
        existing_inv = db.query(models.Invoice).filter(
            models.Invoice.invoice_number == invoice_data.invoice_number,
            models.Invoice.id != invoice_id
        ).first()
        if existing_inv:
            raise HTTPException(status_code=400, detail=f"Invoice number '{invoice_data.invoice_number}' already exists")
        db_invoice.invoice_number = invoice_data.invoice_number

    if invoice_data.invoice_date is not None:
        db_invoice.invoice_date = invoice_data.invoice_date
    if invoice_data.customer_id is not None:
        customer = db.query(models.Customer).filter(models.Customer.id == invoice_data.customer_id).first()
        if not customer:
            raise HTTPException(status_code=400, detail="Customer not found")
        db_invoice.customer_id = invoice_data.customer_id

    if invoice_data.transport is not None:
        db_invoice.transport = invoice_data.transport
    if invoice_data.sale_order is not None:
        db_invoice.sale_order = invoice_data.sale_order
    if invoice_data.payment_terms is not None:
        db_invoice.payment_terms = invoice_data.payment_terms
    if invoice_data.challan_number is not None:
        db_invoice.challan_number = invoice_data.challan_number
    if invoice_data.job_work_reference is not None:
        db_invoice.job_work_reference = invoice_data.job_work_reference
    if invoice_data.job_work_description is not None:
        db_invoice.job_work_description = invoice_data.job_work_description
    if invoice_data.remarks is not None:
        db_invoice.remarks = invoice_data.remarks
    if invoice_data.status is not None:
        db_invoice.status = invoice_data.status

    if invoice_data.items is not None:
        db.query(models.InvoiceItem).filter(models.InvoiceItem.invoice_id == invoice_id).delete()
        
        customer = db.query(models.Customer).filter(models.Customer.id == db_invoice.customer_id).first()
        company = get_company_details(db)
        company_state = (company.state or "").strip().lower()
        customer_state = (customer.state or "").strip().lower() if customer else ""
        is_same_state = bool(company_state and customer_state and company_state == customer_state)

        subtotal = 0.0
        total_gst = 0.0

        for item_data in invoice_data.items:
            product = db.query(models.Product).filter(models.Product.id == item_data.product_id).first()
            if not product:
                raise HTTPException(status_code=400, detail=f"Product with ID {item_data.product_id} not found")
            
            qty = item_data.quantity
            rate = item_data.rate
            basic_amount = qty * rate
            gst_percent = product.gst_percentage or 0.0
            item_gst = basic_amount * (gst_percent / 100.0)

            db_item = models.InvoiceItem(
                invoice_id=db_invoice.id,
                product_id=item_data.product_id,
                quantity=qty,
                rate=rate,
                dc_number=item_data.dc_number,
                dc_date=item_data.dc_date,
                dia=item_data.dia,
                rolls=item_data.rolls,
                gauge=item_data.gauge,
                yarn_count=item_data.yarn_count,
                loop_length=item_data.loop_length,
                gst=item_gst,
                amount=basic_amount
            )
            db.add(db_item)

            subtotal += basic_amount
            total_gst += item_gst

        if is_same_state:
            cgst = total_gst / 2.0
            sgst = total_gst / 2.0
            igst = 0.0
        else:
            cgst = 0.0
            sgst = 0.0
            igst = total_gst

        taxable_total = subtotal + cgst + sgst + igst
        grand_total = float(Decimal(str(taxable_total)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        round_off = grand_total - taxable_total
        amount_words = num_to_words(grand_total)

        db_invoice.subtotal = round(subtotal, 2)
        db_invoice.cgst = round(cgst, 2)
        db_invoice.sgst = round(sgst, 2)
        db_invoice.igst = round(igst, 2)
        db_invoice.round_off = round(round_off, 2)
        db_invoice.grand_total = grand_total
        db_invoice.amount_words = amount_words

        # Keep payment balance in sync when invoice total changes
        alloc_total = db.query(func.coalesce(func.sum(models.PaymentAllocation.allocated_amount), 0.0)).filter(
            models.PaymentAllocation.invoice_id == db_invoice.id
        ).scalar() or 0.0
        inv_status = (db_invoice.status or "unpaid").lower()
        if inv_status == "cancelled":
            db_invoice.paid_amount = 0.0
            db_invoice.balance_due = 0.0
        elif alloc_total > 0.01:
            paid = round(min(alloc_total, grand_total), 2)
            bal = round(max(0.0, grand_total - paid), 2)
            db_invoice.paid_amount = paid
            db_invoice.balance_due = bal
            if bal <= 0.01:
                db_invoice.paid_amount = grand_total
                db_invoice.balance_due = 0.0
                db_invoice.status = "paid"
            else:
                db_invoice.status = "partially_paid"
        elif inv_status == "paid":
            db_invoice.paid_amount = grand_total
            db_invoice.balance_due = 0.0
        else:
            db_invoice.paid_amount = 0.0
            db_invoice.balance_due = grand_total

    db.commit()
    db.refresh(db_invoice)
    return db_invoice


@router.delete("/{invoice_id}")
def delete_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    invoice = db.query(models.Invoice).filter(models.Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
        
    db.delete(invoice)
    db.commit()
    return {"detail": "Invoice deleted successfully"}

@router.patch("/{invoice_id}/status", response_model=schemas.InvoiceResponse)
def update_invoice_status(
    invoice_id: int,
    status_data: dict,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    invoice = db.query(models.Invoice).filter(models.Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    new_status = status_data.get("status", "").lower()
    if new_status not in {"paid", "partially_paid", "unpaid", "cancelled"}:
        raise HTTPException(status_code=422, detail="Status must be paid, partially_paid, unpaid, or cancelled")

    invoice.status = new_status
    grand_total = round(invoice.grand_total or 0.0, 2)
    if new_status == "paid":
        invoice.paid_amount = grand_total
        invoice.balance_due = 0.0
    elif new_status == "cancelled":
        invoice.paid_amount = 0.0
        invoice.balance_due = 0.0
    elif new_status == "unpaid":
        invoice.paid_amount = 0.0
        invoice.balance_due = grand_total
    db.commit()
    db.refresh(invoice)
    return invoice

@router.get(
    "/{invoice_id}/pdf",
    response_class=Response,
    responses={
        200: {
            "content": {"application/pdf": {}},
            "description": "Invoice PDF",
        }
    },
)
def get_pdf(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    invoice = db.query(models.Invoice).filter(models.Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
        
    company = get_company_details(db)
    pdf_buffer = generate_invoice_pdf(invoice, company)
    
    filename = f"Invoice_{invoice.invoice_number}.pdf"
    
    pdf_content = pdf_buffer.getvalue()

    return Response(
        content=pdf_content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(pdf_content)),
        },
    )
