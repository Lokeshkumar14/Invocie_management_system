import datetime
from sqlalchemy import Column, Integer, String, Float, DateTime, Date, ForeignKey, Text
from sqlalchemy.orm import relationship
from app.database.session import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(String, default="admin") # e.g. "admin", "staff"
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    company_name = Column(String, nullable=False, index=True)
    contact_person = Column(String)
    mobile = Column(String)
    email = Column(String)
    gst_number = Column(String, index=True)
    pan_number = Column(String)
    address = Column(Text)
    city = Column(String)
    state = Column(String)
    pincode = Column(String)
    shipping_address = Column(Text)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    invoices = relationship("Invoice", back_populates="customer")
    quotations = relationship("Quotation", back_populates="customer")
    payments = relationship("Payment", back_populates="customer")

class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    product_name = Column(String, nullable=False, index=True)
    hsn = Column(String, default="998821")
    description = Column(Text)
    unit = Column(String)  # e.g., "Meters", "Pcs"
    color = Column(String)
    gauge = Column(String)
    yarn_count = Column(String)
    loop_length = Column(String)
    gst_percentage = Column(Float, default=0.0) # e.g., 5.0, 12.0, 18.0
    price = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

class CompanyDetails(Base):
    __tablename__ = "company_details"

    id = Column(Integer, primary_key=True, index=True)
    company_name = Column(String, nullable=False)
    address = Column(Text)
    gst = Column(String)
    pan = Column(String)
    state = Column(String)  # Company's state for GST (CGST/SGST vs IGST)
    bank_name = Column(String)
    account_number = Column(String)
    ifsc = Column(String)
    branch = Column(String)
    declaration = Column(Text)
    logo = Column(String) # Base64 data URI or path
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

class Invoice(Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    invoice_number = Column(String, unique=True, index=True, nullable=False)
    invoice_date = Column(Date, nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    # `tax_invoice` is the normal sales invoice; `job_work` is for processing
    # charges billed against material supplied by the customer.
    invoice_type = Column(String, nullable=False, default="tax_invoice")
    
    # Extra header fields
    transport = Column(String)
    sale_order = Column(String)
    payment_terms = Column(String)
    challan_number = Column(String)
    job_work_reference = Column(String)
    job_work_description = Column(Text)
    
    # Financial fields
    subtotal = Column(Float, default=0.0)
    cgst = Column(Float, default=0.0)
    sgst = Column(Float, default=0.0)
    igst = Column(Float, default=0.0)
    round_off = Column(Float, default=0.0)
    grand_total = Column(Float, default=0.0)
    paid_amount = Column(Float, default=0.0)
    balance_due = Column(Float, default=0.0)
    amount_words = Column(String)
    remarks = Column(Text)
    status = Column(String, default="unpaid") # paid, partially_paid, unpaid, cancelled
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    customer = relationship("Customer", back_populates="invoices")
    items = relationship("InvoiceItem", back_populates="invoice", cascade="all, delete-orphan")
    payment_allocations = relationship("PaymentAllocation", back_populates="invoice", cascade="all, delete-orphan")

class InvoiceItem(Base):
    __tablename__ = "invoice_items"

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Float, nullable=False)
    rate = Column(Float, nullable=False)
    dc_number = Column(String)
    dc_date = Column(Date)
    dia = Column(String)
    rolls = Column(Float)
    gauge = Column(String)
    yarn_count = Column(String)
    loop_length = Column(String)
    gst = Column(Float, default=0.0)      # GST amount for this item
    amount = Column(Float, nullable=False)   # Total amount for this item (excluding tax or including? usually subtotal, let's store quantity * rate)

    # Relationships
    invoice = relationship("Invoice", back_populates="items")
    product = relationship("Product")

class InvoiceSequence(Base):
    __tablename__ = "invoice_sequences"

    id = Column(Integer, primary_key=True, index=True)
    prefix = Column(String, nullable=False, index=True)
    year = Column(Integer, nullable=False, index=True)
    last_seq = Column(Integer, nullable=False, default=0)

class Quotation(Base):
    __tablename__ = "quotations"

    id = Column(Integer, primary_key=True, index=True)
    quotation_number = Column(String, unique=True, index=True, nullable=False)
    quotation_date = Column(Date, nullable=False)
    valid_until = Column(Date, nullable=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    customer_name = Column(String, nullable=True)
    customer_address = Column(Text, nullable=True)
    customer_gst = Column(String, nullable=True)
    quotation_type = Column(String, nullable=False, default="tax_invoice")
    
    # Extra header fields
    transport = Column(String)
    sale_order = Column(String)
    payment_terms = Column(String)
    challan_number = Column(String)
    job_work_reference = Column(String)
    job_work_description = Column(Text)
    
    # Financial fields
    subtotal = Column(Float, default=0.0)
    cgst = Column(Float, default=0.0)
    sgst = Column(Float, default=0.0)
    igst = Column(Float, default=0.0)
    round_off = Column(Float, default=0.0)
    grand_total = Column(Float, default=0.0)
    amount_words = Column(String)
    remarks = Column(Text)
    status = Column(String, default="pending") # pending, approved, rejected
    converted_invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    customer = relationship("Customer", back_populates="quotations")
    items = relationship("QuotationItem", back_populates="quotation", cascade="all, delete-orphan")
    converted_invoice = relationship("Invoice")

class QuotationItem(Base):
    __tablename__ = "quotation_items"

    id = Column(Integer, primary_key=True, index=True)
    quotation_id = Column(Integer, ForeignKey("quotations.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=True)
    product_name = Column(String, nullable=True)
    quantity = Column(Float, nullable=False)
    rate = Column(Float, nullable=False)
    dc_number = Column(String)
    dc_date = Column(Date)
    dia = Column(String)
    rolls = Column(Float)
    gauge = Column(String)
    yarn_count = Column(String)
    loop_length = Column(String)
    gst = Column(Float, default=0.0)
    amount = Column(Float, nullable=False)

    # Relationships
    quotation = relationship("Quotation", back_populates="items")
    product = relationship("Product")

class QuotationSequence(Base):
    __tablename__ = "quotation_sequences"

    id = Column(Integer, primary_key=True, index=True)
    prefix = Column(String, nullable=False, index=True)
    year = Column(Integer, nullable=False, index=True)
    last_seq = Column(Integer, nullable=False, default=0)


class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    receipt_number = Column(String, unique=True, index=True, nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    amount = Column(Float, nullable=False)
    tds_amount = Column(Float, default=0.0)
    discount_amount = Column(Float, default=0.0)
    unallocated_amount = Column(Float, default=0.0)
    payment_date = Column(Date, nullable=False, index=True)
    payment_mode = Column(String, default="upi") # cash, upi, neft_rtgs, bank_transfer, cheque, other
    reference_no = Column(String)
    notes = Column(Text)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    customer = relationship("Customer", back_populates="payments")
    allocations = relationship("PaymentAllocation", back_populates="payment", cascade="all, delete-orphan")


class PaymentAllocation(Base):
    __tablename__ = "payment_allocations"

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(Integer, ForeignKey("payments.id"), nullable=False, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=False, index=True)
    allocated_amount = Column(Float, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # Relationships
    payment = relationship("Payment", back_populates="allocations")
    invoice = relationship("Invoice", back_populates="payment_allocations")


class PaymentSequence(Base):
    __tablename__ = "payment_sequences"

    id = Column(Integer, primary_key=True, index=True)
    prefix = Column(String, nullable=False, index=True)
    year = Column(Integer, nullable=False, index=True)
    last_seq = Column(Integer, nullable=False, default=0)


