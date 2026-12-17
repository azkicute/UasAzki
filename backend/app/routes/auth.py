import re

from flask import Blueprint, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from app import db
from app.decorators import login_required
from app.models import User

auth_bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def success(message, data=None, code=200):
    return jsonify({"status": "success", "message": message, "data": data}), code


def error(message, code=400):
    return jsonify({"status": "error", "message": message}), code


def user_to_dict(user):
    return {
        "id": user.id,
        "nama": user.nama,
        "email": user.email,
        "role": user.role,  # 'admin' atau 'user'
    }


@auth_bp.route("/register", methods=["POST"])
def register():
    body = request.get_json(silent=True) or {}
    nama = (body.get("nama") or "").strip()
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""

    if not nama or not email or not password:
        return error("Nama, email, dan password wajib diisi")
    if not EMAIL_RE.match(email):
        return error("Format email tidak valid")
    if len(password) < 6:
        return error("Password minimal 6 karakter")
    if User.query.filter_by(email=email).first():
        return error("Email sudah terdaftar", 409)

    # Registrasi publik SELALU menjadi 'user'. Admin hanya dibuat lewat seed/database.
    user = User(
        nama=nama,
        email=email,
        password_hash=generate_password_hash(password),
        role="user",
    )
    db.session.add(user)
    db.session.commit()
    return success("Registrasi berhasil", user_to_dict(user), 201)


@auth_bp.route("/login", methods=["POST"])
def login():
    body = request.get_json(silent=True) or {}
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""

    if not email or not password:
        return error("Email dan password wajib diisi")

    user = User.query.filter_by(email=email).first()
    if not user or not check_password_hash(user.password_hash, password):
        return error("Email atau password salah", 401)

    session.clear()
    session.permanent = True
    session["user_id"] = user.id
    session["role"] = user.role
    return success("Login berhasil", user_to_dict(user))


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return success("Logout berhasil")


@auth_bp.route("/me", methods=["GET"])
@login_required
def me():
    user = db.session.get(User, session["user_id"])
    if not user:
        session.clear()
        return error("Sesi tidak valid, silakan login ulang", 401)
    return success("Sesi aktif", user_to_dict(user))