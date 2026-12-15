from datetime import datetime, timedelta

from flask import render_template, request
from sqlalchemy import func
from models import Invoice, Booking, Room


def init_report_routes(app):
    @app.route("/reports/")
    def report_index():
        paid = Invoice.query.filter_by(status="paid")

        room_rows = (
            paid.join(Booking, Invoice.booking_id == Booking.id)
            .join(Room, Booking.room_id == Room.id)
            .with_entities(Room.room_name, func.sum(Invoice.total_amount).label("revenue"))
            .group_by(Room.id, Room.room_name)
            .all()
        )

        day_str = request.args.get("day")
        try:
            selected_day = datetime.strptime(day_str, "%Y-%m-%d").date() if day_str else datetime.now().date()
        except ValueError:
            selected_day = datetime.now().date()

        day_start = datetime(selected_day.year, selected_day.month, selected_day.day)
        day_end = day_start + timedelta(days=1)

        day_rows = (
            paid.join(Booking, Invoice.booking_id == Booking.id)
            .join(Room, Booking.room_id == Room.id)
            .filter(Invoice.created_at >= day_start, Invoice.created_at < day_end)
            .with_entities(Room.room_name, Invoice.created_at, Invoice.total_amount)
            .order_by(Invoice.created_at)
            .all()
        )
        day_total = sum(float(r.total_amount or 0) for r in day_rows)

        week_start = day_start - timedelta(days=day_start.weekday())
        week_end = week_start + timedelta(days=7)

        week_rows = (
            paid.join(Booking, Invoice.booking_id == Booking.id)
            .filter(Invoice.created_at >= week_start, Invoice.created_at < week_end)
            .with_entities(
                func.date(Invoice.created_at).label("day"),
                func.sum(Invoice.total_amount).label("revenue"),
            )
            .group_by(func.date(Invoice.created_at))
            .order_by(func.date(Invoice.created_at))
            .all()
        )
        week_total = sum(float(r.revenue or 0) for r in week_rows)

        chart_labels = [r.room_name for r in room_rows]
        chart_data = [float(r.revenue or 0) for r in room_rows]

        return render_template(
            "report/index.html",
            room_rows=room_rows,
            day_rows=day_rows,
            week_rows=week_rows,
            day_total=day_total,
            week_total=week_total,
            selected_day=selected_day,
            chart_labels=chart_labels,
            chart_data=chart_data,
        )
