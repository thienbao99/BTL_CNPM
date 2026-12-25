
from decimal import Decimal, InvalidOperation

from flask import (
    render_template,
    request,
    redirect,
    url_for,
    flash
)

from extensions import db
from models import Room, Booking
from controllers.auth_utils import admin_required


def init_room_routes(app):

    ROOM_STATUSES = {
        "available": "Đang hoạt động",
        "maintenance": "Đang bảo trì",
        "inactive": "Ngừng hoạt động"
    }

    ROOM_TYPES = ["Standard", "VIP", "Deluxe", "Family"]

    # =====================================================
    # 1. DANH SÁCH PHÒNG CÔNG KHAI
    # =====================================================
    @app.route("/rooms/")
    def room_index():

        keyword = request.args.get("q", "").strip()
        status = request.args.get("status", "").strip()

        query = Room.query

        if keyword:
            query = query.filter(
                Room.room_name.ilike(f"%{keyword}%")
            )

        if status in ROOM_STATUSES:
            query = query.filter_by(status=status)

        rooms = query.order_by(Room.room_name.asc()).all()

        return render_template(
            "room/index.html",
            rooms=rooms,
            keyword=keyword,
            selected_status=status,
            room_statuses=ROOM_STATUSES
        )

    # =====================================================
    # 2. CHI TIẾT PHÒNG CÔNG KHAI
    # =====================================================
    @app.route("/rooms/<int:room_id>")
    def room_detail(room_id):

        room = Room.query.get_or_404(room_id)

        booking_count = Booking.query.filter_by(
            room_id=room.id
        ).count()

        return render_template(
            "room/detail.html",
            room=room,
            booking_count=booking_count,
            room_statuses=ROOM_STATUSES
        )

    # =====================================================
    # 3. HÀM KIỂM TRA DỮ LIỆU PHÒNG
    # =====================================================
    def validate_room_form(form, room_id=None):

        room_name = form.get("room_name", "").strip()
        room_type = form.get("room_type", "").strip()
        capacity_value = form.get("capacity", "").strip()
        price_value = form.get("hourly_price", "").strip()
        status = form.get("status", "available").strip()

        if not room_name:
            raise ValueError("Vui lòng nhập tên phòng.")

        if len(room_name) > 80:
            raise ValueError("Tên phòng không được vượt quá 80 ký tự.")

        if not room_type or len(room_type) > 50:
            raise ValueError("Loại phòng không hợp lệ.")

        try:
            capacity = int(capacity_value)
        except (ValueError, TypeError):
            raise ValueError("Sức chứa phải là số nguyên.")

        if not 1 <= capacity <= 15:
            raise ValueError("Sức chứa phòng phải từ 1 đến 15 người.")

        try:
            hourly_price = Decimal(price_value)
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError("Giá thuê phải là số hợp lệ.")

        if not hourly_price.is_finite() or hourly_price < 0:
            raise ValueError("Giá thuê không được âm.")

        if hourly_price > Decimal("9999999999.99"):
            raise ValueError("Giá thuê vượt giới hạn cho phép.")

        if status not in ROOM_STATUSES:
            raise ValueError("Trạng thái phòng không hợp lệ.")

        duplicate_query = Room.query.filter(
            db.func.lower(Room.room_name) == room_name.lower()
        )

        if room_id is not None:
            duplicate_query = duplicate_query.filter(
                Room.id != room_id
            )

        if duplicate_query.first():
            raise ValueError("Tên phòng đã tồn tại.")

        return {
            "room_name": room_name,
            "room_type": room_type,
            "capacity": capacity,
            "hourly_price": hourly_price,
            "status": status
        }

    # =====================================================
    # 4. TRANG QUẢN LÝ PHÒNG - CHỈ ADMIN
    # =====================================================
    @app.route("/admin/rooms/")
    @admin_required
    def admin_room_index():

        keyword = request.args.get("q", "").strip()
        status = request.args.get("status", "").strip()

        query = Room.query

        if keyword:
            query = query.filter(
                Room.room_name.ilike(f"%{keyword}%")
            )

        if status in ROOM_STATUSES:
            query = query.filter_by(status=status)

        rooms = query.order_by(Room.room_name.asc()).all()

        return render_template(
            "admin/room/index.html",
            rooms=rooms,
            keyword=keyword,
            selected_status=status,
            room_statuses=ROOM_STATUSES
        )

    # =====================================================
    # 5. THÊM PHÒNG - CHỈ ADMIN
    # =====================================================
    @app.route("/admin/rooms/create", methods=["GET", "POST"])
    @admin_required
    def room_create():

        if request.method == "POST":
            try:
                data = validate_room_form(request.form)

                room = Room(**data)

                db.session.add(room)
                db.session.commit()

                flash("Thêm phòng hát thành công.", "success")

                return redirect(url_for("admin_room_index"))

            except ValueError as exc:
                db.session.rollback()
                flash(str(exc), "danger")

            except Exception:
                db.session.rollback()
                app.logger.exception("Lỗi khi thêm phòng hát")
                flash("Không thể thêm phòng hát.", "danger")

        return render_template(
            "admin/room/form.html",
            room=None,
            room_types=ROOM_TYPES,
            room_statuses=ROOM_STATUSES,
            page_title="Thêm phòng hát"
        )

    # =====================================================
    # 6. CẬP NHẬT PHÒNG - CHỈ ADMIN
    # =====================================================
    @app.route(
        "/admin/rooms/<int:room_id>/edit",
        methods=["GET", "POST"]
    )
    @admin_required
    def room_edit(room_id):

        room = Room.query.get_or_404(room_id)

        if request.method == "POST":
            try:
                data = validate_room_form(
                    request.form,
                    room_id=room.id
                )

                max_guest_count = db.session.query(
                    db.func.max(Booking.guest_count)
                ).filter(
                    Booking.room_id == room.id,
                    Booking.status != "cancelled"
                ).scalar()

                if max_guest_count and data["capacity"] < max_guest_count:
                    raise ValueError(
                        "Không thể giảm sức chứa thấp hơn số khách "
                        "của lịch đặt phòng hiện có."
                    )

                for key, value in data.items():
                    setattr(room, key, value)

                db.session.commit()

                flash("Cập nhật phòng hát thành công.", "success")

                return redirect(url_for("admin_room_index"))

            except ValueError as exc:
                db.session.rollback()
                flash(str(exc), "danger")

            except Exception:
                db.session.rollback()
                app.logger.exception("Lỗi khi cập nhật phòng")
                flash("Không thể cập nhật phòng hát.", "danger")

        return render_template(
            "admin/room/form.html",
            room=room,
            room_types=ROOM_TYPES,
            room_statuses=ROOM_STATUSES,
            page_title="Cập nhật phòng hát"
        )

    # =====================================================
    # 7. XÓA PHÒNG - CHỈ ADMIN
    # =====================================================
    @app.route(
        "/admin/rooms/<int:room_id>/delete",
        methods=["POST"]
    )
    @admin_required
    def room_delete(room_id):

        room = Room.query.get_or_404(room_id)

        has_bookings = Booking.query.filter_by(
            room_id=room.id
        ).first()

        if has_bookings:
            flash(
                "Không thể xóa phòng đã có lịch đặt. "
                "Bạn có thể chuyển phòng sang trạng thái ngừng hoạt động.",
                "warning"
            )
            return redirect(url_for("admin_room_index"))

        try:
            db.session.delete(room)
            db.session.commit()

            flash("Đã xóa phòng hát thành công.", "success")

        except Exception:
            db.session.rollback()
            app.logger.exception("Lỗi khi xóa phòng")
            flash("Không thể xóa phòng hát.", "danger")

        return redirect(url_for("admin_room_index"))
