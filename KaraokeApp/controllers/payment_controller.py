from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from flask import render_template, redirect, url_for, flash, request, abort
from extensions import db
from models import Invoice, Booking, Service, BookingService
from controllers.auth_utils import staff_or_admin_required

VAT_RATE = Decimal("0.10")
VAT_RATE_PERCENT = Decimal("10")


def calculate_total_amount(booking):
    start_time = booking.start_time
    end_time = booking.end_time
    hourly_price = Decimal(str(booking.room.hourly_price))

    if end_time <= start_time:
        raise ValueError("Thời gian kết thúc phải sau thời gian bắt đầu.")

    if hourly_price < 0:
        raise ValueError("Giá phòng không hợp lệ.")

    duration_seconds = Decimal(str((end_time - start_time).total_seconds()))
    duration_minutes = duration_seconds / Decimal("60")
    duration_hours = duration_seconds / Decimal("3600")

    room_amount = (duration_hours * hourly_price).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    services = []
    service_amount = Decimal("0")
    for item in booking.ordered_services:
        line_total = (Decimal(str(item.unit_price)) * item.quantity).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        service_amount += line_total
        services.append({
            "name": item.service.service_name,
            "quantity": item.quantity,
            "unit_price": Decimal(str(item.unit_price)),
            "line_total": line_total,
        })

    before_vat = room_amount + service_amount

    discount_percent = Decimal("0")
    if booking.customer and booking.customer.active_loyalty_card:
        now = datetime.now()
        start_of_month = datetime(now.year, now.month, 1)
        if now.month == 12:
            start_of_next_month = datetime(now.year + 1, 1, 1)
        else:
            start_of_next_month = datetime(now.year, now.month + 1, 1)
        monthly_bookings = Booking.query.filter(
            Booking.customer_id == booking.customer.id,
            Booking.status != "cancelled",
            Booking.start_time >= start_of_month,
            Booking.start_time < start_of_next_month,
        ).count()
        if monthly_bookings >= 10:
            discount_percent = Decimal(str(booking.customer.active_loyalty_card.discount_percent))
    discount_amount = (before_vat * discount_percent / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    # Ưu đãi được trừ TRƯỚC VAT: tiền chịu VAT = trước VAT - giảm giá
    subtotal = before_vat - discount_amount

    vat_amount = (subtotal * VAT_RATE).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    total_amount = subtotal + vat_amount

    return {
        "duration_minutes": duration_minutes,
        "duration_hours": duration_hours,
        "hourly_price": hourly_price,
        "room_amount": room_amount,
        "services": services,
        "service_amount": service_amount,
        "before_vat": before_vat,
        "discount_percent": discount_percent,
        "discount_amount": discount_amount,
        "vat_amount": vat_amount,
        "subtotal": subtotal,
        "total_amount": total_amount,
    }


def recalculate_invoice(booking):
    """
    Tính lại hóa đơn đã lập theo tiền phòng + dịch vụ hiện tại.

    Dùng khi nhân viên thêm/xóa món sau khi đã lập hóa đơn.
    Trả về False nếu đơn đặt phòng chưa có hóa đơn.
    """
    invoice = booking.invoice

    if invoice is None:
        return False

    calculation = calculate_total_amount(booking)

    invoice.room_amount = calculation["room_amount"]
    invoice.service_amount = calculation["service_amount"]
    invoice.discount_amount = calculation["discount_amount"]
    invoice.vat_rate = VAT_RATE_PERCENT
    invoice.vat_amount = calculation["vat_amount"]
    invoice.total_amount = calculation["total_amount"]

    db.session.add(invoice)

    return True


def init_payment_routes(app):
    @app.route("/payments/")
    def payment_index():
        invoices = Invoice.query.order_by(Invoice.created_at.desc()).all()
        return render_template("payment/invoice.html", invoices=invoices)

    @app.route("/payments/booking/<int:booking_id>/preview")
    def payment_preview(booking_id):
        booking = Booking.query.get_or_404(booking_id)

        try:
            calculation = calculate_total_amount(booking)
        except ValueError as exc:
            return str(exc), 400

        services = Service.query.filter_by(
            is_active=True
        ).order_by(
            Service.category,
            Service.service_name
        ).all()

        ordered_services = BookingService.query.filter_by(
            booking_id=booking.id
        ).all()

        return render_template(
            "payment/preview.html",
            booking=booking,
            calculation=calculation,
            services=services,
            ordered_services=ordered_services
        )

    @app.route("/payments/booking/<int:booking_id>/checkout", methods=["POST"])
    def payment_checkout(booking_id):
        booking = Booking.query.get_or_404(booking_id)

        if booking.invoice:
            flash("Đơn đặt phòng này đã được lập hóa đơn.", "warning")
            return redirect(url_for("payment_index"))

        try:
            calculation = calculate_total_amount(booking)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("payment_preview", booking_id=booking_id))

        invoice = Invoice(
            booking_id=booking.id,
            room_amount=calculation["room_amount"],
            service_amount=calculation["service_amount"],
            discount_amount=calculation["discount_amount"],
            vat_rate=VAT_RATE_PERCENT,
            vat_amount=calculation["vat_amount"],
            total_amount=calculation["total_amount"],
            status="paid",
        )
        booking.status = "completed"
        booking.room.status = "available"

        db.session.add(invoice)
        db.session.commit()
        flash(f"Lập hóa đơn cho đơn đặt phòng #{booking.id} thành công.", "success")
        return redirect(url_for("payment_index"))

    # =====================================================
    # MỞ HÓA ĐƠN ĐÃ THU TIỀN ĐỂ ĐIỀU CHỈNH DỊCH VỤ
    # =====================================================
    @app.route("/payments/invoice/<int:invoice_id>/reopen", methods=["POST"])
    @staff_or_admin_required
    def payment_invoice_reopen(invoice_id):
        invoice = db.session.get(Invoice, invoice_id)

        if invoice is None:
            abort(404)

        if invoice.status == "paid":
            try:
                recalculate_invoice(invoice.booking)
                invoice.status = "unpaid"
                db.session.commit()
                flash(
                    f"Hóa đơn #{invoice.id} đã được mở để điều chỉnh dịch vụ.",
                    "warning"
                )
            except Exception:
                db.session.rollback()
                flash("Không thể mở hóa đơn để điều chỉnh.", "danger")

        return redirect(
            url_for("payment_preview", booking_id=invoice.booking_id)
        )

    # =====================================================
    # CHỐT LẠI HÓA ĐƠN SAU KHI ĐIỀU CHỈNH
    # =====================================================
    @app.route("/payments/invoice/<int:invoice_id>/confirm", methods=["POST"])
    @staff_or_admin_required
    def payment_invoice_confirm(invoice_id):
        invoice = db.session.get(Invoice, invoice_id)

        if invoice is None:
            abort(404)

        if invoice.status == "paid":
            flash("Hóa đơn này đã được thu tiền trước đó.", "warning")
        else:
            try:
                recalculate_invoice(invoice.booking)
                invoice.status = "paid"
                db.session.commit()
                flash(
                    f"Hóa đơn #{invoice.id} đã được thu tiền trở lại.",
                    "success"
                )
            except Exception:
                db.session.rollback()
                flash("Không thể thu tiền hóa đơn.", "danger")

        return redirect(
            url_for("payment_preview", booking_id=invoice.booking_id)
        )
