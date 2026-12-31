from decimal import Decimal, InvalidOperation

from flask import (
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort
)

from extensions import db
from models import Service, Booking, BookingService
from controllers.auth_utils import (
    admin_required,
    staff_or_admin_required
)
from controllers.payment_controller import recalculate_invoice


def can_order_services(booking):
    """
    Cho phép thêm/xóa món cho một lượt đặt.

    Chặn 2 trường hợp:
    - lượt đặt đã hủy;
    - hóa đơn ĐÃ THANH TOÁN (phải bấm "Điều chỉnh hóa đơn" mới sửa được).
    """
    if booking is None:
        return False

    if booking.status == "cancelled":
        return False

    invoice = booking.invoice

    if invoice is not None and invoice.status == "paid":
        return False

    return True


def order_block_reason(booking):
    """Lý do không được gọi món - dùng cho thông báo flash."""
    if booking is not None and booking.status == "cancelled":
        return "Lượt đặt này đã hủy nên không gọi món được."

    return (
        "Hóa đơn đã được thanh toán nên không được sửa nữa. "
        'Bấm "Điều chỉnh hóa đơn" ở cuối trang để mở khóa.'
    )


def init_service_routes(app):

    # =====================================================
    # 1. DANH SÁCH THỰC ĐƠN
    # =====================================================
    @app.route("/services/")
    @staff_or_admin_required
    def service_index():
        services = Service.query.filter_by(
            is_active=True
        ).order_by(
            Service.category,
            Service.service_name
        ).all()

        return render_template(
            "service/index.html",
            services=services
        )

    # =====================================================
    # 2. TRANG QUẢN LÝ DỊCH VỤ
    # =====================================================
    @app.route("/services/manage")
    @admin_required
    def service_manage():
        services = Service.query.order_by(
            Service.category,
            Service.service_name
        ).all()

        return render_template(
            "service/manage.html",
            services=services
        )

    # =====================================================
    # HÀM KIỂM TRA ĐƠN GIÁ
    # =====================================================
    def parse_price(value):
        try:
            price = Decimal(value)
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("Đơn giá không hợp lệ.")

        if not price.is_finite() or price <= 0:
            raise ValueError("Đơn giá phải lớn hơn 0.")

        return price

    # =====================================================
    # 3. THÊM MÓN
    # =====================================================
    @app.route("/services/create", methods=["POST"])
    @admin_required
    def service_create():
        name = request.form.get(
            "service_name", ""
        ).strip()

        category = request.form.get(
            "category", ""
        ).strip()

        price_value = request.form.get(
            "unit_price", ""
        ).strip()

        try:
            if not name:
                raise ValueError("Vui lòng nhập tên món.")

            if len(name) > 120:
                raise ValueError("Tên món không được vượt quá 120 ký tự.")

            if category not in ["Đồ ăn", "Đồ uống"]:
                raise ValueError("Loại món không hợp lệ.")

            price = parse_price(price_value)

            service = Service(
                service_name=name,
                category=category,
                unit_price=price,
                is_active=True
            )

            db.session.add(service)
            db.session.commit()

            flash("Thêm món thành công.", "success")

        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")

        except Exception:
            db.session.rollback()
            app.logger.exception("Lỗi thêm món")
            flash("Không thể thêm món. Vui lòng thử lại.", "danger")

        return redirect(url_for("service_manage"))

    # =====================================================
    # 4. SỬA MÓN
    # =====================================================
    @app.route(
        "/services/<int:service_id>/edit",
        methods=["POST"]
    )
    @admin_required
    def service_edit(service_id):
        service = db.session.get(Service, service_id)

        if service is None:
            abort(404)

        name = request.form.get(
            "service_name", ""
        ).strip()

        category = request.form.get(
            "category", ""
        ).strip()

        price_value = request.form.get(
            "unit_price", ""
        ).strip()

        try:
            if not name:
                raise ValueError("Vui lòng nhập tên món.")

            if len(name) > 120:
                raise ValueError("Tên món không được vượt quá 120 ký tự.")

            if category not in ["Đồ ăn", "Đồ uống"]:
                raise ValueError("Loại món không hợp lệ.")

            price = parse_price(price_value)

            service.service_name = name
            service.category = category
            service.unit_price = price

            db.session.commit()

            flash("Cập nhật món thành công.", "success")

        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")

        except Exception:
            db.session.rollback()
            app.logger.exception("Lỗi sửa món")
            flash("Không thể cập nhật món.", "danger")

        return redirect(url_for("service_manage"))

    # =====================================================
    # 5. BẬT / TẮT KINH DOANH
    # =====================================================
    @app.route(
        "/services/<int:service_id>/toggle",
        methods=["POST"]
    )
    @admin_required
    def service_toggle(service_id):
        service = db.session.get(Service, service_id)

        if service is None:
            abort(404)

        try:
            service.is_active = not service.is_active

            db.session.commit()

            if service.is_active:
                flash("Đã mở bán món này.", "success")
            else:
                flash("Đã ngừng bán món này.", "success")

        except Exception:
            db.session.rollback()
            app.logger.exception("Lỗi thay đổi trạng thái món")
            flash("Không thể thay đổi trạng thái món.", "danger")

        return redirect(url_for("service_manage"))

    # =====================================================
    # 6. XÓA MÓN
    # Nếu món đã được gọi thì chỉ ngừng kinh doanh.
    # =====================================================
    @app.route(
        "/services/<int:service_id>/delete",
        methods=["POST"]
    )
    @admin_required
    def service_delete(service_id):
        service = db.session.get(Service, service_id)

        if service is None:
            abort(404)

        try:
            used = BookingService.query.filter_by(
                service_id=service.id
            ).first()

            if used:
                service.is_active = False

                flash(
                    "Món đã có lịch sử gọi. "
                    "Hệ thống chuyển sang ngừng kinh doanh "
                    "để bảo toàn dữ liệu.",
                    "warning"
                )
            else:
                db.session.delete(service)

                flash("Xóa món thành công.", "success")

            db.session.commit()

        except Exception:
            db.session.rollback()
            app.logger.exception("Lỗi xóa món")
            flash("Không thể xóa món.", "danger")

        return redirect(url_for("service_manage"))

    # =====================================================
    # 7. XEM VÀ THÊM MÓN VÀO PHÒNG ĐANG SỬ DỤNG
    # =====================================================
    @app.route(
        "/bookings/<int:booking_id>/services",
        methods=["GET", "POST"]
    )
    @staff_or_admin_required
    def booking_services(booking_id):
        booking = db.session.get(Booking, booking_id)

        if booking is None:
            abort(404)

        # GET: trang gọi món đã gộp vào trang hóa đơn (cửa duy nhất)
        if request.method == "GET":
            return redirect(
                url_for("payment_preview", booking_id=booking.id)
            )

        if not can_order_services(booking):
            flash(order_block_reason(booking), "warning")
            return redirect(
                url_for("payment_preview", booking_id=booking.id)
            )

        if request.method == "POST":
            try:
                service_id = int(
                    request.form.get("service_id", "")
                )

                quantity = int(
                    request.form.get("quantity", "")
                )

                if quantity < 1:
                    raise ValueError("Số lượng phải lớn hơn 0.")

                service = db.session.get(Service, service_id)

                if service is None or not service.is_active:
                    raise ValueError(
                        "Món không tồn tại hoặc đã ngừng kinh doanh."
                    )

                existing_item = BookingService.query.filter_by(
                    booking_id=booking.id,
                    service_id=service.id
                ).first()

                if existing_item:
                    existing_item.quantity += quantity
                else:
                    order_item = BookingService(
                        booking_id=booking.id,
                        service_id=service.id,
                        quantity=quantity,
                        unit_price=service.unit_price
                    )

                    db.session.add(order_item)

                invoice_updated = recalculate_invoice(booking)

                db.session.commit()

                flash(
                    f"Đã thêm {quantity} phần "
                    f"{service.service_name}.",
                    "success"
                )

                if invoice_updated:
                    flash(
                        "Hóa đơn đã được tính lại theo danh sách món mới.",
                        "info"
                    )

            except (ValueError, TypeError) as exc:
                db.session.rollback()
                flash(str(exc), "danger")

            except Exception:
                db.session.rollback()
                app.logger.exception("Lỗi gọi món")
                flash("Không thể thêm món vào phòng.", "danger")

            return redirect(
                url_for("payment_preview", booking_id=booking.id)
            )

    # =====================================================
    # 8. XÓA MÓN ĐÃ GỌI NHẦM
    # =====================================================
    @app.route(
        "/bookings/<int:booking_id>/services/<int:item_id>/delete",
        methods=["POST"]
    )
    @staff_or_admin_required
    def booking_service_delete(booking_id, item_id):
        booking = db.session.get(Booking, booking_id)

        if booking is None:
            abort(404)

        if not can_order_services(booking):
            flash(order_block_reason(booking), "warning")
            return redirect(
                url_for("payment_preview", booking_id=booking.id)
            )

        item = db.session.get(BookingService, item_id)

        if item is None or item.booking_id != booking.id:
            abort(404)

        try:
            db.session.delete(item)

            invoice_updated = recalculate_invoice(booking)

            db.session.commit()

            flash("Đã xóa món khỏi danh sách gọi.", "success")

            if invoice_updated:
                flash(
                    "Hóa đơn đã được tính lại theo danh sách món mới.",
                    "info"
                )

        except Exception:
            db.session.rollback()
            app.logger.exception("Lỗi xóa món đã gọi")
            flash("Không thể xóa món.", "danger")

        return redirect(
            url_for("payment_preview", booking_id=booking.id)
        )