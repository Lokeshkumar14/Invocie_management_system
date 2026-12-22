import os
from dotenv import load_dotenv

# Load local development settings before importing modules that read them.
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.database.session import engine, Base, SessionLocal, add_missing_invoice_columns
from app.models import models
from app.auth import security
from app.api import auth, customers, products, invoices, quotations, reports, settings, payments

# Ensure database tables exist
Base.metadata.create_all(bind=engine)
add_missing_invoice_columns()

# Ensure default admin account is seeded for single-credential login
db = SessionLocal()
try:
    admin = db.query(models.User).filter(models.User.username == "admin").first()
    if not admin:
        db.add(models.User(
            username="admin",
            hashed_password=security.get_password_hash("admin123"),
            role="admin"
        ))
        db.commit()
    
    # Also support environment-configured admin
    initial_admin_username = os.getenv("INITIAL_ADMIN_USERNAME")
    initial_admin_password = os.getenv("INITIAL_ADMIN_PASSWORD")
    if initial_admin_username and initial_admin_password:
        env_admin = db.query(models.User).filter(models.User.username == initial_admin_username).first()
        if not env_admin:
            db.add(models.User(
                username=initial_admin_username,
                hashed_password=security.get_password_hash(initial_admin_password),
                role="admin"
            ))
            db.commit()
finally:
    db.close()

app = FastAPI(
    title="Textile Invoice & Billing Management System API",
    version="1.1.0"
)

# CORS middleware supporting simultaneous multi-device local network and localhost access
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://.*$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Routers under /api
app.include_router(auth.router, prefix="/api")
app.include_router(customers.router, prefix="/api")
app.include_router(products.router, prefix="/api")
app.include_router(invoices.router, prefix="/api")
app.include_router(quotations.router, prefix="/api")
app.include_router(reports.router, prefix="/api")
app.include_router(settings.router, prefix="/api")
app.include_router(payments.router, prefix="/api")

@app.get("/")
def read_root():
    return {"status": "running", "message": "Textile Invoicing API is online"}
