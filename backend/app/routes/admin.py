from datetime import date, datetime

from flask import Blueprint, jsonify, request
from sqlalchemy import inspect as sa_inspect

from app import db
from app.decorators import admin_required
from app.models import Booking, Homestay, Paket

admin_bp = Blueprint("admin", __name__)

# Kesepakatan kelompok
STATUS_BOOKING = ["Menunggu Konfirmasi", "Dikonfirmasi", "Ditolak", "Selesai"]
TIPE_ITEM = ["homestay", "paket"]


def success(message, data=None, code=200):
    return jsonify({"status": "success", "message": message, "data": data}), code


def error(message, code=400):
    return jsonify({"status": "error", "message": message}), code


def serialize(obj):
    """Ubah model SQLAlchemy jadi dict (pakai to_dict() bila model punya)."""
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    result = {}
    for col in sa_inspect(obj).mapper.column_attrs:
        value = getattr(obj, col.key)
        if isinstance(value, (date, datetime)):
            value = value.isoformat()
        result[col.key] = value
    return result


def editable_fields(model, payload):
    """Ambil hanya key payload yang memang kolom model (kecuali id)."""
    cols = {c.key for c in sa_inspect(model).mapper.column_attrs}
    return {k: v for k, v in payload.items() if k in cols and k != "id"}


# ---------- CRUD generik untuk Homestay & Paket Wisata ----------
def register_crud(path, model, label):
    def list_items():
        items = model.query.order_by(model.id.desc()).all()
        return success(f"Daftar {label} berhasil diambil", [serialize(i) for i in items])

    def create_item():
        payload = request.get_json(silent=True) or {}
        fields = editable_fields(model, payload)
        if not fields:
            return error("Data tidak boleh kosong")
        try:
            item = model(**fields)
            db.session.add(item)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return error(f"Gagal menyimpan {label}: {e}")
        return success(f"{label} berhasil ditambahkan", serialize(item), 201)

    def get_item(item_id):
        item = db.session.get(model, item_id)
        if not item:
            return error(f"{label} tidak ditemukan", 404)
        return success(f"Detail {label}", serialize(item))

    def update_item(item_id):
        item = db.session.get(model, item_id)
        if not item:
            return error(f"{label} tidak ditemukan", 404)
        payload = request.get_json(silent=True) or {}
        fields = editable_fields(model, payload)
        if not fields:
            return error("Tidak ada data yang diubah")
        try:
            for k, v in fields.items():
                setattr(item, k, v)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return error(f"Gagal mengubah {label}: {e}")
        return success(f"{label} berhasil diperbarui", serialize(item))

    def delete_item(item_id):
        item = db.session.get(model, item_id)
        if not item:
            return error(f"{label} tidak ditemukan", 404)
        tipe = "homestay" if model is Homestay else "paket"
        aktif = Booking.query.filter(
            Booking.tipe_item == tipe,
            Booking.item_id == item_id,
            Booking.status.in_(["Menunggu Konfirmasi", "Dikonfirmasi"]),
        ).first()
        if aktif:
            return error(f"{label} masih memiliki pesanan aktif, tidak bisa dihapus", 409)
        try:
            db.session.delete(item)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return error(f"Gagal menghapus {label}: {e}")
        return success(f"{label} berhasil dihapus")

    # nama endpoint unik per path supaya tidak bentrok
    admin_bp.add_url_rule(f"/{path}", f"{path}_list", admin_required(list_items), methods=["GET"])
    admin_bp.add_url_rule(f"/{path}", f"{path}_create", admin_required(create_item), methods=["POST"])
    admin_bp.add_url_rule(f"/{path}/<int:item_id>", f"{path}_get", admin_required(get_item), methods=["GET"])
    admin_bp.add_url_rule(f"/{path}/<int:item_id>", f"{path}_update", admin_required(update_item), methods=["PUT"])
    admin_bp.add_url_rule(f"/{path}/<int:item_id>", f"{path}_delete", admin_required(delete_item), methods=["DELETE"])


register_crud("homestay", Homestay, "Homestay")
register_crud("paket", Paket, "Paket Wisata")


# ---------- Verifikasi / ubah status pesanan ----------
@admin_bp.route("/bookings", methods=["GET"])
@admin_required
def list_bookings():
    query = Booking.query
    status = request.args.get("status")
    if status:
        if status not in STATUS_BOOKING:
            return error("Filter status tidak valid")
        query = query.filter_by(status=status)
    bookings = query.order_by(Booking.id.desc()).all()
    return success("Daftar pesanan berhasil diambil", [serialize(b) for b in bookings])


@admin_bp.route("/bookings/<int:booking_id>/status", methods=["PUT"])
@admin_required
def update_booking_status(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking:
        return error("Pesanan tidak ditemukan", 404)

    payload = request.get_json(silent=True) or {}
    status_baru = payload.get("status")
    if status_baru not in STATUS_BOOKING:
        return error(
            "Status tidak valid. Pilihan: " + ", ".join(f"'{s}'" for s in STATUS_BOOKING)
        )

    status_lama = booking.status
    if status_lama in ("Ditolak", "Selesai"):
        return error(f"Pesanan sudah '{status_lama}' dan tidak dapat diubah lagi", 409)

    if status_baru == "Selesai" and status_lama != "Dikonfirmasi":
        return error("Hanya pesanan 'Dikonfirmasi' yang bisa diubah menjadi 'Selesai'", 409)

    # Dikonfirmasi = mengunci tanggal -> cek bentrok dengan booking terkonfirmasi lain
    if status_baru == "Dikonfirmasi":
        bentrok = Booking.query.filter(
            Booking.id != booking.id,
            Booking.tipe_item == booking.tipe_item,
            Booking.item_id == booking.item_id,
            Booking.status == "Dikonfirmasi",
            Booking.tanggal_mulai <= booking.tanggal_selesai,
            Booking.tanggal_selesai >= booking.tanggal_mulai,
        ).first()
        if bentrok:
            return error("Tanggal bentrok dengan pesanan lain yang sudah dikonfirmasi", 409)

    booking.status = status_baru
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return error(f"Gagal mengubah status: {e}")

    return success(f"Status pesanan diubah menjadi '{status_baru}'", serialize(booking))