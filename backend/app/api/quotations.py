import re
from typing import List, Optional
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_
from decimal import Decimal, ROUND_HALF_UP

from app.database.session import get_db
from app.models import models
from app.schemas import schemas
from app.auth import security
from app.utils.number_to_words import num_to_words
from app.pdf.pdf_service import generate_quotation_pdf
from app.api.invoices import get_company_details

router = APIRouter(prefix="/quotations", tags=["quotations"])

def generate_next_quotation_number(db: Session, quotation_date: date) -> str:
    prefix = "QT"
    year = quotation_date.year

    seq_record = db.query(models.QuotationSequence).filter(
        models.QuotationSequence.prefix == prefix,
        models.QuotationSequence.year == year
    ).first()

    existing_quotes = db.query(models.Quotation.quotation_number).all()
    max_db_seq = 0
    pattern = re.compile(rf"^{re.escape(prefix)}-{year}-(\d+)$", re.IGNORECASE)
    for (q_num,) in existing_quotes:
        if q_num:
            match = pattern.match(q_num.strip())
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
        existing = db.query(models.Quotation).filter(models.Quotation.quotation_number == candidate).first()
        if not existing:
            break
        next_seq += 1

    if seq_record:
        seq_record.last_seq = max(seq_record.last_seq, next_seq)
    else:
        seq_record = models.QuotationSequence(prefix=prefix, year=year, last_seq=next_seq)
        db.add(seq_record)
    db.commit()

    return candidate

@router.get("", response_model=List[schemas.QuotationResponse])
def read_quotations(
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    query = db.query(models.Quotation)
    
    if status_filter:
        query = query.filter(models.Quotation.status == status_filter)
        
    if search:
        search_term = f"%{search.strip()}%"
        query = query.outerjoin(models.Customer).filter(
            or_(
                models.Quotation.quotation_number.ilike(search_term),
                models.Quotation.customer_name.ilike(search_term),
                models.Customer.company_name.ilike(search_term),
            )
        )
        
    return query.order_by(desc(models.Quotation.quotation_date), desc(models.Quotation.id)).all()

@router.get("/{quotation_id}", response_model=schemas.QuotationResponse)
def read_quotation(
    quotation_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    quotation = db.query(models.Quotation).filter(models.Quotation.id == quotation_id).first()
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")
    return quotation

@router.post("", response_model=schemas.QuotationResponse, status_code=status.HTTP_201_CREATED)
def create_quotation(
    quotation_data: schemas.QuotationCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    customer = None
    customer_name = quotation_data.customer_name
    customer_address = quotation_data.customer_address
    customer_gst = quotation_data.customer_gst

    if quotation_data.customer_id:
        customer = db.query(models.Customer).filter(models.Customer.id == quotation_data.customer_id).first()
        if customer:
            customer_name = customer_name or customer.company_name
            customer_address = customer_address or customer.address
            customer_gst = customer_gst or customer.gst_number

    if not customer and customer_name and customer_name.strip():
        c_name = customer_name.strip()
        customer = db.query(models.Customer).filter(models.Customer.company_name.ilike(c_name)).first()
        if not customer:
            customer = models.Customer(
                company_name=c_name,
                address=customer_address,
                gst_number=customer_gst
            )
            db.add(customer)
            db.flush()
        quotation_data.customer_id = customer.id
            
    # Fetch Company Details to compare states for tax calculation
    company = get_company_details(db)
    company_state = (company.state or "").strip().lower()
    customer_state = (customer.state or "").strip().lower() if customer and customer.state else ""
    is_intrastate = (company_state == customer_state) if company_state and customer_state else True
    
    # Auto-generate Quotation Number if not explicitly provided
    quotation_number = quotation_data.quotation_number
    if not quotation_number or not quotation_number.strip():
        quotation_number = generate_next_quotation_number(db, quotation_data.quotation_date)
    else:
        existing = db.query(models.Quotation).filter(models.Quotation.quotation_number == quotation_number).first()
        if existing:
            raise HTTPException(status_code=400, detail="Quotation number already exists")

    # Calculate Financials
    subtotal = Decimal('0.00')
    total_cgst = Decimal('0.00')
    total_sgst = Decimal('0.00')
    total_igst = Decimal('0.00')
    
    items_to_create = []
    
    for item in quotation_data.items:
        product = None
        prod_name = item.product_name
        product_id = item.product_id
        gst_percentage = 0.0

        if product_id:
            product = db.query(models.Product).filter(models.Product.id == product_id).first()
            if product:
                prod_name = prod_name or product.product_name
                gst_percentage = product.gst_percentage or 0.0

        if not product and prod_name and prod_name.strip():
            p_name = prod_name.strip()
            product = db.query(models.Product).filter(models.Product.product_name.ilike(p_name)).first()
            if not product:
                product = models.Product(
                    product_name=p_name,
                    unit="kg",
                    price=float(item.rate),
                    gst_percentage=0.0
                )
                db.add(product)
                db.flush()
            product_id = product.id

        qty = Decimal(str(item.quantity))
        rate = Decimal(str(item.rate))
        item_amount = (qty * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        subtotal += item_amount
        
        gst_pct = Decimal(str(gst_percentage))
        item_gst_amount = (item_amount * gst_pct / Decimal('100')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        
        if is_intrastate:
            cgst_val = (item_gst_amount / Decimal('2')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            sgst_val = item_gst_amount - cgst_val
            total_cgst += cgst_val
            total_sgst += sgst_val
        else:
            total_igst += item_gst_amount
            
        q_item = models.QuotationItem(
            product_id=product_id or (product.id if product else None),
            product_name=prod_name,
            quantity=float(qty),
            rate=float(rate),
            dc_number=item.dc_number,
            dc_date=item.dc_date,
            dia=item.dia,
            rolls=item.rolls,
            gauge=item.gauge,
            yarn_count=item.yarn_count,
            loop_length=item.loop_length,
            gst=float(item_gst_amount),
            amount=float(item_amount)
        )
        items_to_create.append(q_item)

    total_tax = total_cgst + total_sgst + total_igst
    raw_grand_total = subtotal + total_tax
    rounded_grand_total = raw_grand_total.quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    round_off = rounded_grand_total - raw_grand_total
    
    words = num_to_words(float(rounded_grand_total))

    db_quotation = models.Quotation(
        quotation_number=quotation_number,
        quotation_date=quotation_data.quotation_date,
        valid_until=quotation_data.valid_until,
        customer_id=quotation_data.customer_id or (customer.id if customer else None),
        customer_name=customer_name,
        customer_address=customer_address,
        customer_gst=customer_gst,
        quotation_type=quotation_data.quotation_type,
        transport=quotation_data.transport,
        sale_order=quotation_data.sale_order,
        payment_terms=quotation_data.payment_terms,
        challan_number=quotation_data.challan_number,
        job_work_reference=quotation_data.job_work_reference,
        job_work_description=quotation_data.job_work_description,
        remarks=quotation_data.remarks,
        status=quotation_data.status or "pending",
        subtotal=float(subtotal),
        cgst=float(total_cgst),
        sgst=float(total_sgst),
        igst=float(total_igst),
        round_off=float(round_off),
        grand_total=float(rounded_grand_total),
        amount_words=words,
        items=items_to_create
    )

    db.add(db_quotation)
    db.commit()
    db.refresh(db_quotation)
    return db_quotation

@router.put("/{quotation_id}", response_model=schemas.QuotationResponse)
def update_quotation(
    quotation_id: int,
    quotation_data: schemas.QuotationUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    db_quotation = db.query(models.Quotation).filter(models.Quotation.id == quotation_id).first()
    if not db_quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")

    customer = None
    if quotation_data.customer_id:
        customer = db.query(models.Customer).filter(models.Customer.id == quotation_data.customer_id).first()
    elif quotation_data.customer_name and quotation_data.customer_name.strip():
        c_name = quotation_data.customer_name.strip()
        customer = db.query(models.Customer).filter(models.Customer.company_name.ilike(c_name)).first()
        if not customer:
            customer = models.Customer(
                company_name=c_name,
                address=quotation_data.customer_address,
                gst_number=quotation_data.customer_gst
            )
            db.add(customer)
            db.flush()
        db_quotation.customer_id = customer.id

    company = get_company_details(db)
    company_state = (company.state or "").strip().lower()
    customer_state = (customer.state or "").strip().lower() if customer and customer.state else ""
    is_intrastate = (company_state == customer_state) if company_state and customer_state else True

    # Update simple fields
    for field in ["quotation_number", "quotation_date", "valid_until", "customer_id",
                  "customer_name", "customer_address", "customer_gst", "quotation_type",
                  "transport", "sale_order", "payment_terms", "challan_number",
                  "job_work_reference", "job_work_description", "remarks", "status"]:
        val = getattr(quotation_data, field, None)
        if val is not None:
            setattr(db_quotation, field, val)

    # If items are provided, recalculate items & totals
    if quotation_data.items is not None:
        db.query(models.QuotationItem).filter(models.QuotationItem.quotation_id == quotation_id).delete()
        
        subtotal = Decimal('0.00')
        total_cgst = Decimal('0.00')
        total_sgst = Decimal('0.00')
        total_igst = Decimal('0.00')
        
        items_to_create = []
        for item in quotation_data.items:
            product = None
            prod_name = item.product_name
            product_id = item.product_id
            gst_percentage = 0.0

            if product_id:
                product = db.query(models.Product).filter(models.Product.id == product_id).first()
                if product:
                    prod_name = prod_name or product.product_name
                    gst_percentage = product.gst_percentage or 0.0

            if not product and prod_name and prod_name.strip():
                p_name = prod_name.strip()
                product = db.query(models.Product).filter(models.Product.product_name.ilike(p_name)).first()
                if not product:
                    product = models.Product(
                        product_name=p_name,
                        unit="kg",
                        price=float(item.rate),
                        gst_percentage=0.0
                    )
                    db.add(product)
                    db.flush()
                product_id = product.id

            qty = Decimal(str(item.quantity))
            rate = Decimal(str(item.rate))
            item_amount = (qty * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            subtotal += item_amount
            
            gst_pct = Decimal(str(gst_percentage))
            item_gst_amount = (item_amount * gst_pct / Decimal('100')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            
            if is_intrastate:
                cgst_val = (item_gst_amount / Decimal('2')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                sgst_val = item_gst_amount - cgst_val
                total_cgst += cgst_val
                total_sgst += sgst_val
            else:
                total_igst += item_gst_amount
                
            q_item = models.QuotationItem(
                quotation_id=quotation_id,
                product_id=product_id or (product.id if product else None),
                product_name=prod_name,
                quantity=float(qty),
                rate=float(rate),
                dc_number=item.dc_number,
                dc_date=item.dc_date,
                dia=item.dia,
                rolls=item.rolls,
                gauge=item.gauge,
                yarn_count=item.yarn_count,
                loop_length=item.loop_length,
                gst=float(item_gst_amount),
                amount=float(item_amount)
            )
            items_to_create.append(q_item)

        total_tax = total_cgst + total_sgst + total_igst
        raw_grand_total = subtotal + total_tax
        rounded_grand_total = raw_grand_total.quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        round_off = rounded_grand_total - raw_grand_total
        
        db_quotation.subtotal = float(subtotal)
        db_quotation.cgst = float(total_cgst)
        db_quotation.sgst = float(total_sgst)
        db_quotation.igst = float(total_igst)
        db_quotation.round_off = float(round_off)
        db_quotation.grand_total = float(rounded_grand_total)
        db_quotation.amount_words = num_to_words(float(rounded_grand_total))
        db_quotation.items = items_to_create

    db.commit()
    db.refresh(db_quotation)
    return db_quotation

@router.patch("/{quotation_id}/status", response_model=schemas.QuotationResponse)
def update_quotation_status(
    quotation_id: int,
    status_data: dict,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    quotation = db.query(models.Quotation).filter(models.Quotation.id == quotation_id).first()
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")
    new_status = status_data.get("status", "").lower()
    if new_status not in {"approved", "rejected", "pending"}:
        raise HTTPException(status_code=422, detail="Status must be approved, rejected, or pending")
    quotation.status = new_status
    db.commit()
    db.refresh(quotation)
    return quotation

@router.delete("/{quotation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_quotation(
    quotation_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    quotation = db.query(models.Quotation).filter(models.Quotation.id == quotation_id).first()
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")
        
    db.delete(quotation)
    db.commit()
    return None

@router.get("/{quotation_id}/pdf")
def download_quotation_pdf(
    quotation_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(security.get_current_user)
):
    quotation = db.query(models.Quotation).filter(models.Quotation.id == quotation_id).first()
    if not quotation:
        raise HTTPException(status_code=404, detail="Quotation not found")
        
    company = get_company_details(db)
    pdf_buffer = generate_quotation_pdf(quotation, company)
    filename = f"Quotation_{quotation.quotation_number}.pdf"
    
    return Response(
        content=pdf_buffer.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )
