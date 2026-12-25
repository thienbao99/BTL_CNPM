
from datetime import datetime

from flask import (
    render_template,
    request,
    redirect,
    url_for,
    flash,
    jsonify
)

from extensions import db
from models import Booking, Room, Customer


def init_booking_routes(app):

    # -----------------------------------------------------
    # Hàm dùng chung: kiểm tra phòng có được phép đặt không
    # -----------------------------------------------------
    def room_can_be_booked(room):
        blocked_statuses = {
            "maintenance",
            "unavailable",
            "inactive",
            "bảo trì",
            "ngừng hoạt động",
            "không hoạt động"
        }

        status = (room.status or "").strip().lower()
        return status not in blocked_statuses

    # -----------------------------------------------------
    # Hàm dùng chung: kiểm tra dữ liệu thời gian
    # -----------------------------------------------------
    def parse_booking_times(start_value, end_value):
        try:
            start_time = datetime.fromisoformat(start_value)
            end_time = datetime.fromisoformat(end_value)
        except (TypeError, ValueError):
            raise ValueError("Thời gian đặt phòng không hợp lệ.")

        if start_time < datetime.now():
            raise ValueError("Không thể đặt phòng trong quá khứ.")

        if end_time <= start_time:
            raise ValueError("Giờ kết thúc phải sau giờ bắt đầu.")

        return start_time, end_time

    # -----------------------------------------------------
    # Hàm dùng chung: kiểm tra phòng có bị trùng lịch không
    # -----------------------------------------------------
    def has_booking_overlap(room_id, start_time, end_time):
        return Booking.query.filter(
            Booking.room_id == room_id,
            Booking.status != "cancelled",
            Booking.start_time < end_time,
            Booking.end_time > start_time
        ).first() is not None

    # =====================================================
    # 1. DANH SÁCH ĐẶT PHÒNG
    # =====================================================
    @app.route("/bookings/")
    def booking_index():
        bookings = Booking.query.order_by(
            Booking.start_time.desc()
        ).all()

        return render_template(
            "booking/index.html",
            bookings=bookings
        )

    # =====================================================
    # 2. TRA CỨU KHÁCH HÀNG BẰNG SỐ ĐIỆN THOẠI
    # =====================================================
    @app.route("/bookings/api/lookup-customer")
    def booking_lookup_customer():
        phone = request.args.get("phone", "").strip()

        if not phone or len(phone) < 9:
            return jsonify({
                "found": False,
                "message": "Số điện thoại chưa đủ ký tự."
            })

        customer = Customer.query.filter_by(
            phone=phone
        ).first()

        if not customer:
            return jsonify({"found": False})

        active_card = customer.active_loyalty_card

        return jsonify({
            "found": True,
            "id": customer.id,
            "full_name": customer.full_name,
            "phone": customer.phone,
            "email": customer.email or "",
            "is_vip": bool(active_card),
            "card_code": (
                active_card.card_code if active_card else None
            ),
            "discount_percent": (
                float(active_card.discount_percent)
                if active_card else 0.0
            ),
            "booking_count": len(customer.bookings)
        })

    # =====================================================
    # 3. API KIỂM TRA PHÒNG TRỐNG THEO KHUNG GIỜ
    # =====================================================
    @app.route("/bookings/api/available-rooms")
    def booking_available_rooms():
        start_value = request.args.get("start_time", "")
        end_value = request.args.get("end_time", "")
        guest_count = request.args.get("guest_count", type=int)

        if not start_value or not end_value or guest_count is None:
            return jsonify({
                "success": False,
                "message": "Vui lòng nhập thời gian và số lượng khách."
            }), 400

        try:
            start_time, end_time = parse_booking_times(
                start_value,
                end_value
            )

            if not 1 <= guest_count <= 15:
                raise ValueError("Số khách phải từ 1 đến 15 người.")

        except ValueError as exc:
            return jsonify({
                "success": False,
                "message": str(exc)
            }), 400

        rooms = Room.query.order_by(Room.room_name).all()
        available_rooms = []

        for room in rooms:
            if not room_can_be_booked(room):
                continue

            if guest_count > min(room.capacity, 15):
                continue

            if has_booking_overlap(
                room.id,
                start_time,
                end_time
            ):
                continue

            available_rooms.append({
                "id": room.id,
                "room_name": room.room_name,
                "room_type": room.room_type,
                "capacity": room.capacity,
                "hourly_price": float(room.hourly_price or 0)
            })

        return jsonify({
            "success": True,
            "count": len(available_rooms),
            "rooms": available_rooms
        })

    # =====================================================
    # 4. TẠO PHIẾU ĐẶT PHÒNG
    # =====================================================
    @app.route("/bookings/create", methods=["GET", "POST"])
    def booking_create():
        rooms = Room.query.order_by(Room.room_name).all()

        if request.method == "POST":
            try:
                room_id = int(request.form.get("room_id", ""))
                guest_count = int(
                    request.form.get("guest_count", "")
                )

                start_time, end_time = parse_booking_times(
                    request.form.get("start_time"),
                    request.form.get("end_time")
                )

                customer_name = request.form.get(
                    "customer_name", ""
                ).strip()

                customer_phone = request.form.get(
                    "customer_phone", ""
                ).strip()

                room = db.session.get(Room, room_id)

                if room is None:
                    raise ValueError("Phòng hát không tồn tại.")

                if not room_can_be_booked(room):
                    raise ValueError(
                        "Phòng hiện không hoạt động hoặc đang bảo trì."
                    )

                if not 1 <= guest_count <= min(room.capacity, 15):
                    raise ValueError(
                        "Số khách phải từ 1 đến tối đa 15 người "
                        "và không vượt sức chứa phòng."
                    )

                if customer_phone and not customer_phone.isdigit():
                    raise ValueError(
                        "Số điện thoại chỉ được chứa chữ số."
                    )

                if customer_phone and not 9 <= len(customer_phone) <= 12:
                    raise ValueError(
                        "Số điện thoại phải có từ 9 đến 12 chữ số."
                    )

                if not customer_name and not customer_phone:
                    raise ValueError(
                        "Vui lòng nhập thông tin khách hàng."
                    )

                # Kiểm tra lịch trùng lần cuối trước khi lưu
                if has_booking_overlap(
                    room_id,
                    start_time,
                    end_time
                ):
                    raise ValueError(
                        "Phòng đã có lịch đặt trùng khung giờ. "
                        "Vui lòng chọn phòng hoặc thời gian khác."
                    )

                # Tìm khách hàng theo số điện thoại
                customer_id = None

                if customer_phone:
                    customer = Customer.query.filter_by(
                        phone=customer_phone
                    ).first()

                    if customer:
                        customer_id = customer.id
                        customer_name = customer.full_name
                    else:
                        if not customer_name:
                            raise ValueError(
                                "Vui lòng nhập họ tên khách hàng mới."
                            )

                        customer = Customer(
                            full_name=customer_name,
                            phone=customer_phone
                        )

                        db.session.add(customer)
                        db.session.flush()

                        customer_id = customer.id

                if not customer_name:
                    raise ValueError("Vui lòng nhập họ tên khách hàng.")

                booking = Booking(
                    room_id=room_id,
                    customer_id=customer_id,
                    customer_name=customer_name,
                    customer_phone=customer_phone or None,
                    guest_count=guest_count,
                    start_time=start_time,
                    end_time=end_time,
                    status="booked"
                )

                db.session.add(booking)
                db.session.commit()

                flash(
                    f"Đặt phòng {room.room_name} thành công "
                    f"cho khách hàng {customer_name}.",
                    "success"
                )

                return redirect(url_for("booking_index"))

            except (ValueError, TypeError) as exc:
                db.session.rollback()
                flash(str(exc), "danger")

            except Exception:
                db.session.rollback()
                app.logger.exception("Lỗi khi tạo phiếu đặt phòng")

                flash(
                    "Có lỗi xảy ra khi lưu đặt phòng. "
                    "Vui lòng kiểm tra dữ liệu và thử lại.",
                    "danger"
                )

        return render_template(
            "booking/create.html",
            rooms=rooms,
            prefill_room_id=request.args.get(
                "room_id", type=int
            ),
            prefill_phone=request.args.get("phone", ""),
            prefill_name=request.args.get("name", "")
        )
