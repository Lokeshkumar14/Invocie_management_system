from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import List, Optional
from datetime import date, datetime

# Token & Auth
class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    username: Optional[str] = None
    role: Optional[str] = None

class UserLogin(BaseModel):
    username: str
    password: str

class UserCreate(BaseModel):
    username: str
    password: str
    role: Optional[str] = "admin"

class UserResponse(BaseModel):
    id: int
    username: str
    role: str
    created_at: datetime

    class Config:
        from_attributes = True

# Customer Schemas
class CustomerBase(BaseModel):
    company_name: str
    contact_person: Optional[str] = None
    mobile: Optional[str] = None
    email: Optional[EmailStr] = None
    gst_number: Optional[str] = None
    pan_number: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    shipping_address: Optional[str] = None

    @field_validator("email", mode="before")
    @classmethod
    def blank_email_is_none(cls, value):
        """Allow optional email fields submitted as empty form strings."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

class CustomerCreate(CustomerBase):
    pass

class CustomerUpdate(BaseModel):
    company_name: Optional[str] = None
    contact_person: Optional[str] = None
    mobile: Optional[str] = None
    email: Optional[EmailStr] = None
    gst_number: Optional[str] = None
    pan_number: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    shipping_address: Optional[str] = None

    @field_validator("email", mode="before")
    @classmethod
    def blank_email_is_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

class CustomerResponse(CustomerBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True

# Product Schemas
class ProductBase(BaseModel):
    product_name: str
    hsn: Optional[str] = "998821"
    description: Optional[str] = None
    unit: Optional[str] = None
    color: Optional[str] = None
    gauge: Optional[str] = None
    yarn_count: Optional[str] = None
    loop_length: Optional[str] = None
    gst_percentage: float = 0.0
    price: float = 0.0

class ProductCreate(ProductBase):
    pass

class ProductUpdate(BaseModel):
    product_name: Optional[str] = None
    hsn: Optional[str] = None
    description: Optional[str] = None
    unit: Optional[str] = None
    color: Optional[str] = None
    gauge: Optional[str] = None
    yarn_count: Optional[str] = None
    loop_length: Optional[str] = None
    gst_percentage: Optional[float] = None
    price: Optional[float] = None

class ProductResponse(ProductBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True

# Company Details Schemas
class CompanyDetailsBase(BaseModel):
    company_name: str
    address: Optional[str] = None
    gst: Optional[str] = None
    pan: Optional[str] = None
    state: Optional[str] = None
    bank_name: Optional[str] = None
    account_number: Optional[str] = None
    ifsc: Optional[str] = None
    branch: Optional[str] = None
    declaration: Optional[str] = None
    logo: Optional[str] = None  # Base64 string or image URL

class CompanyDetailsCreate(CompanyDetailsBase):
    pass

class CompanyDetailsResponse(CompanyDetailsBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True

# Invoice Items
class InvoiceItemBase(BaseModel):
    product_id: int
    quantity: float
    rate: float
    dc_number: Optional[str] = None
    dc_date: Optional[date] = None
    dia: Optional[str] = None
    rolls: Optional[float] = None
    gauge: Optional[str] = None
    yarn_count: Optional[str] = None
    loop_length: Optional[str] = None

class InvoiceItemCreate(InvoiceItemBase):
    pass

class InvoiceItemResponse(BaseModel):
    id: int
    invoice_id: int
    product_id: int
    quantity: float
    rate: float
    dc_number: Optional[str] = None
    dc_date: Optional[date] = None
    dia: Optional[str] = None
    rolls: Optional[float] = None
    gauge: Optional[str] = None
    yarn_count: Optional[str] = None
    loop_length: Optional[str] = None
    gst: float
    amount: float
    product: Optional[ProductResponse] = None

    class Config:
        from_attributes = True

# Invoice
class InvoiceBase(BaseModel):
    invoice_number: str
    invoice_date: date
    customer_id: int
    invoice_type: str = "tax_invoice"
    transport: Optional[str] = None
    sale_order: Optional[str] = None
    payment_terms: Optional[str] = None
    challan_number: Optional[str] = None
    job_work_reference: Optional[str] = None
    job_work_description: Optional[str] = None
    remarks: Optional[str] = None
    status: Optional[str] = "unpaid"

class InvoiceCreate(InvoiceBase):
    items: List[InvoiceItemCreate]

class InvoiceUpdate(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    customer_id: Optional[int] = None
    invoice_type: Optional[str] = None
    transport: Optional[str] = None
    sale_order: Optional[str] = None
    payment_terms: Optional[str] = None
    challan_number: Optional[str] = None
    job_work_reference: Optional[str] = None
    job_work_description: Optional[str] = None
    remarks: Optional[str] = None
    status: Optional[str] = None
    items: Optional[List[InvoiceItemCreate]] = None

class InvoiceResponse(InvoiceBase):
    id: int
    subtotal: float
    cgst: float
    sgst: float
    igst: float
    round_off: float
    grand_total: float
    paid_amount: float = 0.0
    balance_due: float = 0.0
    amount_words: str
    created_at: datetime
    customer: CustomerResponse
    items: List[InvoiceItemResponse]

    class Config:
        from_attributes = True

# Quotation Items
class QuotationItemBase(BaseModel):
    product_id: Optional[int] = None
    product_name: Optional[str] = None
    quantity: float
    rate: float
    dc_number: Optional[str] = None
    dc_date: Optional[date] = None
    dia: Optional[str] = None
    rolls: Optional[float] = None
    gauge: Optional[str] = None
    yarn_count: Optional[str] = None
    loop_length: Optional[str] = None

class QuotationItemCreate(QuotationItemBase):
    pass

class QuotationItemResponse(BaseModel):
    id: int
    quotation_id: int
    product_id: Optional[int] = None
    product_name: Optional[str] = None
    quantity: float
    rate: float
    dc_number: Optional[str] = None
    dc_date: Optional[date] = None
    dia: Optional[str] = None
    rolls: Optional[float] = None
    gauge: Optional[str] = None
    yarn_count: Optional[str] = None
    loop_length: Optional[str] = None
    gst: float
    amount: float
    product: Optional[ProductResponse] = None

    class Config:
        from_attributes = True

# Quotation
class QuotationBase(BaseModel):
    quotation_number: Optional[str] = None
    quotation_date: date
    valid_until: Optional[date] = None
    customer_id: Optional[int] = None
    customer_name: Optional[str] = None
    customer_address: Optional[str] = None
    customer_gst: Optional[str] = None
    quotation_type: str = "tax_invoice"
    transport: Optional[str] = None
    sale_order: Optional[str] = None
    payment_terms: Optional[str] = None
    challan_number: Optional[str] = None
    job_work_reference: Optional[str] = None
    job_work_description: Optional[str] = None
    remarks: Optional[str] = None
    status: Optional[str] = "pending"

class QuotationCreate(QuotationBase):
    items: List[QuotationItemCreate]

class QuotationUpdate(BaseModel):
    quotation_number: Optional[str] = None
    quotation_date: Optional[date] = None
    valid_until: Optional[date] = None
    customer_id: Optional[int] = None
    customer_name: Optional[str] = None
    customer_address: Optional[str] = None
    customer_gst: Optional[str] = None
    quotation_type: Optional[str] = None
    transport: Optional[str] = None
    sale_order: Optional[str] = None
    payment_terms: Optional[str] = None
    challan_number: Optional[str] = None
    job_work_reference: Optional[str] = None
    job_work_description: Optional[str] = None
    remarks: Optional[str] = None
    status: Optional[str] = None
    items: Optional[List[QuotationItemCreate]] = None

class QuotationResponse(QuotationBase):
    id: int
    quotation_number: str
    subtotal: float
    cgst: float
    sgst: float
    igst: float
    round_off: float
    grand_total: float
    amount_words: str
    converted_invoice_id: Optional[int] = None
    created_at: datetime
    customer: Optional[CustomerResponse] = None
    items: List[QuotationItemResponse] = []

    class Config:
        from_attributes = True


# Analytics / Report Schemas
class DailySales(BaseModel):
    date: date
    sales: float
    count: int

class MonthlySales(BaseModel):
    month: str
    sales: float
    count: int

class CustomerSales(BaseModel):
    customer_id: int
    company_name: str
    sales: float
    count: int

class ProductSales(BaseModel):
    product_id: int
    product_name: str
    quantity: float
    sales: float

class GSTReportItem(BaseModel):
    invoice_number: str
    invoice_date: date
    customer_name: str
    gst_number: Optional[str] = None
    subtotal: float
    cgst: float
    sgst: float
    igst: float
    grand_total: float

class DashboardStats(BaseModel):
    today_sales: float
    monthly_sales: float
    invoices_count: int
    customers_count: int
    products_count: int
    gst_collected: float
    paid_count: int = 0
    partial_count: int = 0
    unpaid_count: int = 0
    paid_amount: float = 0.0
    partial_amount: float = 0.0
    unpaid_amount: float = 0.0
    collected_amount: float = 0.0
    pending_amount: float = 0.0


# Payment Schemas
class PaymentAllocationInput(BaseModel):
    invoice_id: int
    allocated_amount: float


class PaymentAllocationResponse(BaseModel):
    id: int
    payment_id: int
    invoice_id: int
    allocated_amount: float
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    invoice_grand_total: Optional[float] = None
    invoice_status: Optional[str] = None
    invoice_balance_due: Optional[float] = None

    class Config:
        from_attributes = True


class PaymentCreate(BaseModel):
    customer_id: int
    amount: float = Field(..., ge=0)
    tds_amount: float = Field(0.0, ge=0)
    discount_amount: float = Field(0.0, ge=0)
    payment_date: date
    payment_mode: str = "upi"
    reference_no: Optional[str] = None
    notes: Optional[str] = None
    auto_allocate: bool = True
    allocations: Optional[List[PaymentAllocationInput]] = None


class PaymentResponse(BaseModel):
    id: int
    receipt_number: str
    customer_id: int
    customer_name: Optional[str] = None
    amount: float
    tds_amount: float = 0.0
    discount_amount: float = 0.0
    total_settled: float = 0.0
    unallocated_amount: float = 0.0
    payment_date: date
    payment_mode: str
    reference_no: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    allocations: List[PaymentAllocationResponse] = []

    class Config:
        from_attributes = True


class AllocationPreviewRequest(BaseModel):
    customer_id: int
    amount: float = Field(..., ge=0)
    tds_amount: float = Field(0.0, ge=0)
    discount_amount: float = Field(0.0, ge=0)
    auto_allocate: bool = True
    allocations: Optional[List[PaymentAllocationInput]] = None


class AllocationPreviewItem(BaseModel):
    invoice_id: int
    invoice_number: str
    invoice_date: date
    grand_total: float
    already_paid: float
    balance_before: float
    allocate_amount: float
    balance_after: float
    status_before: str
    status_after: str


class AllocationPreviewResponse(BaseModel):
    total_available: float
    total_pending_before: float
    total_allocated: float
    remaining_pending: float
    advance_credit: float
    items: List[AllocationPreviewItem] = []


class CustomerPaymentSummary(BaseModel):
    customer_id: int
    company_name: str
    contact_person: Optional[str] = None
    mobile: Optional[str] = None
    email: Optional[str] = None
    gst_number: Optional[str] = None
    total_invoices: int = 0
    paid_invoices: int = 0
    partial_invoices: int = 0
    unpaid_invoices: int = 0
    total_billed: float = 0.0
    total_paid: float = 0.0
    pending_amount: float = 0.0
    advance_credit: float = 0.0
    last_payment_date: Optional[date] = None
    oldest_unpaid_date: Optional[date] = None
    days_outstanding: int = 0


class PaymentStats(BaseModel):
    total_billed: float = 0.0
    total_collected: float = 0.0
    total_pending: float = 0.0
    total_advance_credit: float = 0.0
    collected_today: float = 0.0
    collected_this_month: float = 0.0
    collection_rate: float = 0.0
    active_customers_count: int = 0
    pending_customers_count: int = 0
    partial_customers_count: int = 0
    settled_customers_count: int = 0
    paid_invoices_count: int = 0
    partial_invoices_count: int = 0
    unpaid_invoices_count: int = 0
    payments_count: int = 0
    aging_0_30: float = 0.0
    aging_31_60: float = 0.0
    aging_60_plus: float = 0.0


class CustomerPaymentDetailResponse(BaseModel):
    summary: CustomerPaymentSummary
    invoices: List[InvoiceResponse] = []
    payments: List[PaymentResponse] = []

# GST Lookup Schemas
class GSTCaptchaResponse(BaseModel):
    session_id: str
    captcha_image: str

class GSTVerifyRequest(BaseModel):
    session_id: str
    gstin: str
    captcha: str

class GSTTaxpayerResponse(BaseModel):
    gstin: str
    company_name: str
    trade_name: Optional[str] = ""
    legal_name: Optional[str] = ""
    contact_person: Optional[str] = ""
    mobile: Optional[str] = ""
    email: Optional[str] = ""
    pan_number: Optional[str] = ""
    address: Optional[str] = ""
    city: Optional[str] = ""
    state: Optional[str] = ""
    pincode: Optional[str] = ""
    status: Optional[str] = "Active"
    taxpayer_type: Optional[str] = ""
    constitution: Optional[str] = ""
