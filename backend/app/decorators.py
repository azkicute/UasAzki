from functools import wraps

from flask import jsonify, session


def _error(message, code):
    return jsonify({"status": "error", "message": message}), code


def login_required(f):
    """Hanya user yang sudah login (admin maupun user)."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return _error("Anda harus login terlebih dahulu", 401)
        return f(*args, **kwargs)
    return wrapper


def role_required(*roles):
    """Batasi akses berdasarkan role, contoh: @role_required('admin')."""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return _error("Anda harus login terlebih dahulu", 401)
            if session.get("role") not in roles:
                return _error("Anda tidak memiliki hak akses untuk fitur ini", 403)
            return f(*args, **kwargs)
        return wrapper
    return decorator


admin_required = role_required("admin")
user_required = role_required("user")