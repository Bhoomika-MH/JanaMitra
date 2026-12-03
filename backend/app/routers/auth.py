"""Authentication & RBAC endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from ..config import settings
from ..database import db
from ..security import (
    create_access_token,
    get_current_user,
    hash_password,
    sanitize_text,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=3, max_length=128)


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=4, max_length=160)
    password: str = Field(..., min_length=6, max_length=128)
    ward: str = Field(default="Ward 151 — Koramangala", max_length=120)
    phone: str = Field(default="", max_length=30)


@router.post("/login")
def login(body: LoginRequest):
    email = body.email.strip().lower()
    user = db.query_one("SELECT * FROM users WHERE LOWER(email) = ?", (email,))
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.get("is_active", 1):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated. Contact an administrator.",
        )

    token = create_access_token(user)
    db.insert(
        """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
           VALUES (?, ?, ?, 'User Login', 'User', ?, ?)""",
        (user["id"], user["name"], user["role"], user["id"], f"Authenticated as {user['role']} ({user['ward']})"),
    )
    safe_user = {
        "id": user["id"],
        "name": user["name"],
        "email": user["email"],
        "role": user["role"],
        "ward": user["ward"],
        "department_id": user.get("department_id"),
        "phone": user.get("phone", ""),
    }
    return {"access_token": token, "token_type": "bearer", "user": safe_user}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest):
    email = body.email.strip().lower()
    existing = db.query_one("SELECT id FROM users WHERE LOWER(email) = ?", (email,))
    if existing:
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    name = sanitize_text(body.name, 120)
    ward = sanitize_text(body.ward, 120) or "Ward 151 — Koramangala"
    phone = sanitize_text(body.phone, 30)
    pw_hash = hash_password(body.password)

    # Registration strictly creates citizen accounts; privileged roles require Admin creation
    uid = db.insert(
        """INSERT INTO users (name, email, password_hash, role, ward, phone)
           VALUES (?, ?, ?, 'citizen', ?, ?)""",
        (name, email, pw_hash, ward, phone),
    )
    user = db.query_one("SELECT * FROM users WHERE id = ?", (uid,))
    token = create_access_token(user)
    db.insert(
        """INSERT INTO audit_logs (actor_id, actor, actor_role, action, entity, entity_id, details)
           VALUES (?, ?, 'citizen', 'Citizen Registered', 'User', ?, ?)""",
        (uid, name, uid, f"New citizen account in {ward}"),
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "role": user["role"],
            "ward": user["ward"],
            "department_id": user.get("department_id"),
        },
    }


@router.get("/me")
def me(user: dict = Depends(get_current_user)):
    row = db.query_one(
        "SELECT id, name, email, role, ward, department_id, phone, is_active FROM users WHERE id = ?",
        (user["id"],),
    )
    if not row:
        raise HTTPException(status_code=404, detail="User not found.")
    return row


@router.get("/demo-accounts")
def demo_accounts():
    """Returns clearly labelled hackathon demo accounts strictly in non-production environments."""
    if settings.ENV == "production":
        return {
            "enabled": False,
            "env": settings.ENV,
            "note": "Demonstration accounts are disabled in production mode.",
            "accounts": [],
        }
    return {
        "enabled": True,
        "env": settings.ENV,
        "note": "Synthetic demo accounts seeded for development/hackathon evaluation only.",
        "default_password": "password123",
        "accounts": [
            {"label": "Citizen (Koramangala)", "email": "demo@civicsense.in", "role": "citizen", "ward": "Ward 151 — Koramangala"},
            {"label": "Citizen 2 (Hindi/EN)", "email": "priya@civicsense.in", "role": "citizen", "ward": "Ward 151 — Koramangala"},
            {"label": "Citizen 3 (Kannada)", "email": "kiran.kn@civicsense.in", "role": "citizen", "ward": "Ward 151 — Koramangala"},
            {"label": "Citizen 4 (Tamil)", "email": "divya.ta@civicsense.in", "role": "citizen", "ward": "Ward 151 — Koramangala"},
            {"label": "Field Officer (All Wards)", "email": "officer@bbmp.gov.in", "role": "officer", "ward": "All Wards"},
            {"label": "Ward 151 Officer (Scoped)", "email": "ward151@bbmp.gov.in", "role": "officer", "ward": "Ward 151 — Koramangala"},
            {"label": "Supervisor (All Wards)", "email": "supervisor@bbmp.gov.in", "role": "supervisor", "ward": "All Wards"},
            {"label": "Administrator", "email": "admin@civicsense.in", "role": "admin", "ward": "All Wards"},
        ],
    }
