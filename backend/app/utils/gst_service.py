import time
import uuid
import base64
import threading
import re
import requests
from typing import Dict, Any, Tuple, Optional
from fastapi import HTTPException

BASE_URL = "https://services.gst.gov.in/services"
SESSION_TTL_SECONDS = 600  # 10 minutes

# In-memory session store: session_id -> {"session": requests.Session, "created_at": float}
# NO PNG files are ever saved to disk. Everything stays purely in-memory.
_session_store: Dict[str, Dict[str, Any]] = {}
_lock = threading.Lock()

INDIAN_STATES = [
    'Andhra Pradesh', 'Arunachal Pradesh', 'Assam', 'Bihar', 'Chhattisgarh',
    'Goa', 'Gujarat', 'Haryana', 'Himachal Pradesh', 'Jharkhand',
    'Karnataka', 'Kerala', 'Madhya Pradesh', 'Maharashtra', 'Manipur',
    'Meghalaya', 'Mizoram', 'Nagaland', 'Odisha', 'Punjab',
    'Rajasthan', 'Sikkim', 'Tamil Nadu', 'Telangana', 'Tripura',
    'Uttar Pradesh', 'Uttarakhand', 'West Bengal',
    'Andaman and Nicobar Islands', 'Chandigarh', 'Dadra and Nagar Haveli and Daman and Diu',
    'Delhi', 'Jammu and Kashmir', 'Ladakh', 'Lakshadweep', 'Puducherry'
]

GST_STATE_CODES = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "28": "Andhra Pradesh",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
}


def _cleanup_expired_sessions():
    """Remove expired sessions from in-memory cache."""
    now = time.time()
    expired = [
        sid for sid, data in _session_store.items()
        if now - data.get("created_at", 0) > SESSION_TTL_SECONDS
    ]
    for sid in expired:
        session_obj = _session_store.pop(sid, None)
        if session_obj and "session" in session_obj:
            try:
                session_obj["session"].close()
            except Exception:
                pass


def fetch_gst_captcha() -> Tuple[str, str]:
    """
    Creates a new requests.Session(), hits the GST portal,
    fetches the CAPTCHA image in-memory, encodes it to base64 Data URL,
    and returns (session_id, base64_image_data_url).
    Does NOT write any file to disk.
    """
    with _lock:
        _cleanup_expired_sessions()

    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    })

    try:
        # Step 1: Open search page to initiate session and establish cookies
        page_resp = session.get(f"{BASE_URL}/searchtp", timeout=20)
        page_resp.raise_for_status()

        # Step 2: Fetch CAPTCHA image stream
        captcha_resp = session.get(
            f"{BASE_URL}/captcha",
            headers={
                "Referer": f"{BASE_URL}/searchtp",
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            },
            timeout=20,
        )
        captcha_resp.raise_for_status()

        content_type = captcha_resp.headers.get("Content-Type", "").lower()
        if "image" not in content_type and len(captcha_resp.content) < 50:
            raise RuntimeError(
                f"GST portal returned invalid captcha content: {captcha_resp.text[:200]}"
            )

        # Convert image bytes directly to base64 Data URL without disk I/O
        b64_img = base64.b64encode(captcha_resp.content).decode("ascii")
        data_uri = f"data:image/png;base64,{b64_img}"

        session_id = str(uuid.uuid4())

        with _lock:
            _session_store[session_id] = {
                "session": session,
                "created_at": time.time(),
            }

        return session_id, data_uri

    except Exception as e:
        session.close()
        raise HTTPException(
            status_code=502,
            detail=f"Unable to connect to GST Portal CAPTCHA service: {str(e)}"
        )


def _map_state(state_code: str, portal_state_str: Optional[str]) -> str:
    """Map GST state to match our dropdown state list."""
    # 1. Try state code lookup (first 2 digits of GSTIN)
    if state_code in GST_STATE_CODES:
        return GST_STATE_CODES[state_code]

    # 2. Try match against portal state string
    if portal_state_str:
        portal_clean = str(portal_state_str).strip().lower()
        for s in INDIAN_STATES:
            if s.lower() == portal_clean or portal_clean in s.lower() or s.lower() in portal_clean:
                return s

    return ""


def extract_address_details(result: Dict[str, Any], gstin: str) -> Tuple[str, str, str, str]:
    """
    Robustly extracts (formatted_address, city, state, pincode) from GST portal response.
    Supports:
    - pradr as dict with 'adr' full string (official services.gst.gov.in format)
    - pradr as dict with 'addr' dict or 'addr' string
    - pradr as raw string
    - pradr with direct fields (bno, bnm, st, loc, dst, etc.)
    - adadr (additional addresses) fallback
    - pincode with and without spaces (e.g. 641 607 -> 641607)
    - city / district resolution from structured fields or address tokens
    - state derived from first 2 digits of GSTIN (statutory Indian GST standard)
    """
    raw_addr_str = ""
    city = ""
    state = ""
    pincode = ""

    # Locate principal address or fallback
    pradr = result.get("pradr")
    if not pradr and isinstance(result.get("adadr"), list) and len(result["adadr"]) > 0:
        pradr = result["adadr"][0]
    if not pradr:
        pradr = result.get("address") or result.get("principalAddress") or {}

    addr_obj = {}

    if isinstance(pradr, str):
        raw_addr_str = pradr.strip()
    elif isinstance(pradr, dict):
        # 1. Official portal format: pradr has 'adr' full address string
        if pradr.get("adr") and isinstance(pradr.get("adr"), str):
            raw_addr_str = pradr["adr"].strip()

        # 2. Nested 'addr' object or string
        if pradr.get("addr"):
            if isinstance(pradr["addr"], str):
                raw_addr_str = raw_addr_str or pradr["addr"].strip()
            elif isinstance(pradr["addr"], dict):
                addr_obj = pradr["addr"]

        # 3. Direct fields in pradr dictionary
        if not addr_obj:
            addr_obj = pradr

    # Extract structured fields from addr_obj if present
    if isinstance(addr_obj, dict) and addr_obj:
        # Pincode
        if addr_obj.get("pncd") or addr_obj.get("pincode"):
            pincode = str(addr_obj.get("pncd") or addr_obj.get("pincode")).strip()

        # City / District
        city = str(addr_obj.get("city") or addr_obj.get("dst") or addr_obj.get("district") or addr_obj.get("loc") or "").strip()

        # Assemble parts if raw_addr_str was not already set
        parts = []
        for key in ["flno", "floor", "bno", "doorNo", "bnm", "buildingName", "st", "street", "loc", "locality"]:
            val = str(addr_obj.get(key) or "").strip()
            if val and val not in parts:
                parts.append(val)
        if parts and not raw_addr_str:
            raw_addr_str = ", ".join(parts)

    formatted_address = raw_addr_str

    # Extract pincode using regex if not explicitly set
    if not pincode and formatted_address:
        # Match 6-digit PIN with optional space/hyphen (e.g. 641 607 or 641607)
        pin_match = re.search(r'\b([1-9][0-9]{2})\s*[-]?\s*([0-9]{3})\b', formatted_address)
        if pin_match:
            pincode = pin_match.group(1) + pin_match.group(2)

    # State extraction:
    # First 2 digits of GSTIN are authoritative in Indian GST (e.g., 33 -> Tamil Nadu, 29 -> Karnataka)
    state_code = gstin[:2] if len(gstin) >= 2 else ""
    stcd_from_obj = addr_obj.get("stcd") if isinstance(addr_obj, dict) else None
    state = _map_state(state_code, stcd_from_obj)

    # Fallback to searching state name in formatted address
    if not state and formatted_address:
        for s in INDIAN_STATES:
            if re.search(r'\b' + re.escape(s) + r'\b', formatted_address, re.IGNORECASE):
                state = s
                break

    # City extraction fallback: parse token before pincode/state in address
    if not city and formatted_address:
        tokens = [t.strip() for t in formatted_address.split(',') if t.strip()]
        for tok in reversed(tokens):
            clean_tok = re.sub(r'[-\d]', '', tok).strip()
            if clean_tok and clean_tok.lower() != (state or "").lower() and len(clean_tok) > 2:
                city = clean_tok
                break

    return formatted_address, city, state, pincode


def extract_contact_info(result: Dict[str, Any], address_str: str, trade_name: str, legal_name: str) -> Tuple[str, str, str]:
    """
    Attempts to extract (contact_person, mobile, email) from:
    1. GST portal metadata (promoters, members, signatories)
    2. Legal proprietor name (when distinct from trade name)
    3. Phone/email patterns embedded in address text
    Note: The Indian Government GST Public Portal restricts direct mobile/email publication for privacy.
    """
    contact_person = ""
    mobile = ""
    email = ""

    # 1. Check for contact person in result dictionary
    for k in ["contactPerson", "authSignatory", "signatory", "promoter", "authorizedSignatory"]:
        if result.get(k) and isinstance(result[k], str) and result[k].strip():
            contact_person = result[k].strip()
            break
    
    # Check members/directors array (mbr)
    if not contact_person and isinstance(result.get("mbr"), list) and len(result["mbr"]) > 0:
        first_m = result["mbr"][0]
        if isinstance(first_m, str):
            contact_person = first_m.strip()
        elif isinstance(first_m, dict) and first_m.get("name"):
            contact_person = str(first_m["name"]).strip()

    # In Proprietorships, if trade_name and legal_name differ, legal_name is the owner/proprietor
    constitution = str(result.get("ctb") or "").lower()
    if not contact_person and legal_name:
        if "proprietor" in constitution or "individual" in constitution or (trade_name and legal_name.lower() != trade_name.lower()):
            contact_person = legal_name

    # 2. Extract mobile from result or address text
    for k in ["mobile", "mobileNumber", "mob", "phone", "contactNo", "cell"]:
        if result.get(k) and isinstance(result[k], str) and re.search(r'[6-9]\d{9}', result[k]):
            mobile = re.sub(r'\D', '', result[k])[-10:]
            break

    if not mobile and address_str:
        m = re.search(r'(?:cell|mob|mobile|phone|ph|tel)?[.:\s]*([6-9]\d{4}\s*\d{5}|[6-9]\d{9})\b', address_str, re.IGNORECASE)
        if m:
            clean_digits = re.sub(r'\D', '', m.group(1))
            if len(clean_digits) == 10:
                mobile = clean_digits

    # 3. Extract email from result or address text
    for k in ["email", "emailId", "emailAddress", "mail"]:
        if result.get(k) and isinstance(result[k], str) and "@" in result[k]:
            email = result[k].strip()
            break

    if not email and address_str:
        m_email = re.search(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', address_str)
        if m_email:
            email = m_email.group(0).strip()

    return contact_person, mobile, email


def verify_and_fetch_taxpayer_details(session_id: str, gstin: str, captcha: str) -> Dict[str, Any]:
    """
    Submits taxpayer lookup using the existing in-memory session.
    Parses and returns structured customer details.
    """
    cleaned_gstin = gstin.strip().upper()
    cleaned_captcha = captcha.strip()

    if not cleaned_gstin or len(cleaned_gstin) != 15:
        raise HTTPException(status_code=400, detail="GSTIN must be exactly 15 alphanumeric characters.")

    if not cleaned_captcha:
        raise HTTPException(status_code=400, detail="CAPTCHA code cannot be empty.")

    with _lock:
        session_data = _session_store.get(session_id)

    if not session_data:
        raise HTTPException(
            status_code=400,
            detail="CAPTCHA session has expired or is invalid. Please refresh the CAPTCHA."
        )

    session: requests.Session = session_data["session"]

    try:
        url = f"{BASE_URL}/api/search/taxpayerDetails"
        response = session.post(
            url,
            json={
                "gstin": cleaned_gstin,
                "captcha": cleaned_captcha,
            },
            headers={
                "Accept": "application/json, text/plain, */*",
                "Content-Type": "application/json",
                "Referer": f"{BASE_URL}/searchtp",
            },
            timeout=25,
        )

        try:
            result = response.json()
        except ValueError:
            raise HTTPException(
                status_code=502,
                detail=f"GST Portal returned non-JSON response: {response.text[:200]}"
            )

        # Handle portal error codes
        if isinstance(result, dict) and result.get("errorCode"):
            err_code = str(result.get("errorCode", ""))
            err_msg = result.get("message") or ""

            if err_code == "SWEB_9000":
                raise HTTPException(
                    status_code=400,
                    detail="Incorrect CAPTCHA code entered. Please try again with a new CAPTCHA."
                )
            elif err_code == "SWEB_9001":
                raise HTTPException(
                    status_code=404,
                    detail="No taxpayer found with the provided GSTIN number."
                )
            else:
                detail_text = err_msg if err_msg else f"GST Portal error ({err_code})"
                raise HTTPException(status_code=400, detail=detail_text)

        # Parse extracted taxpayer data
        legal_name = (result.get("lgnm") or result.get("legalName") or "").strip()
        trade_name = (result.get("tradeNam") or result.get("tradeName") or "").strip()
        company_name = trade_name if trade_name else (legal_name or result.get("name") or "")

        # Extract PAN (first 2 digits are state code, next 10 are PAN)
        gstin_val = (result.get("gstin") or cleaned_gstin).strip().upper()
        pan_val = result.get("pan") or (gstin_val[2:12] if len(gstin_val) >= 12 else "")

        # Extract Address, City, State, Pincode
        formatted_address, city, state, pincode = extract_address_details(result, gstin_val)

        # Extract Contact Person, Mobile, Email
        contact_person, mobile, email = extract_contact_info(result, formatted_address, trade_name, legal_name)

        status = result.get("sts") or "Active"
        taxpayer_type = result.get("dty") or ""
        constitution = result.get("ctb") or ""

        return {
            "gstin": gstin_val,
            "company_name": company_name,
            "trade_name": trade_name,
            "legal_name": legal_name,
            "contact_person": contact_person,
            "mobile": mobile,
            "email": email,
            "pan_number": pan_val,
            "address": formatted_address,
            "city": city,
            "state": state,
            "pincode": pincode,
            "status": status,
            "taxpayer_type": taxpayer_type,
            "constitution": constitution,
        }

    except HTTPException:
        raise
    except requests.RequestException as e:
        raise HTTPException(
            status_code=502,
            detail=f"Network error while communicating with GST Portal: {str(e)}"
        )
    finally:
        # Clean up session from memory after verification attempt
        with _lock:
            popped = _session_store.pop(session_id, None)
            if popped and "session" in popped:
                try:
                    popped["session"].close()
                except Exception:
                    pass
