from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from flask import render_template, redirect, url_for, flash
from extensions import db
from models import Invoice, Booking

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

    vat_amount = (before_vat * VAT_RATE).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    subtotal = before_vat - discount_amount
    total_amount = subtotal + vat_amount

    return {
        "duration_minutes": duration_minutes,
        "duration_hours": duration_hours,
        "hourly_price": hourly_price,
        "room_amount": room_amount,
        "services": services,
        "service_amount": service_amount,
        "discount_percent": discount_percent,
        "discount_amount": discount_amount,
        "vat_amount": vat_amount,
        "subtotal": subtotal,
        "total_amount": total_amount,
    }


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
        return render_template("payment/preview.html", booking=booking, calculation=calculation)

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
