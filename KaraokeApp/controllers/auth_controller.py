from flask import (
    render_template,
    request,
    redirect,
    url_for,
    flash
)

from flask_login import (
    login_user,
    logout_user,
    current_user,
    login_required
)

from werkzeug.security import (
    check_password_hash,
    generate_password_hash
)

from extensions import db, login_manager
from models import User, Customer, Booking


def init_auth_routes(app):
    @login_manager.user_loader
    def load_user(user_id):
        try:
            user = db.session.get(User, int(user_id))

            if user and user.is_active:
                return user

            return None

        except (TypeError, ValueError):
            return None
    # ==========================================
    # ĐĂNG NHẬP
    # ==========================================
    @app.route("/auth/login", methods=["GET", "POST"])
    def auth_login():

        if current_user.is_authenticated:
            if current_user.role == "customer":
                return redirect(url_for("my_bookings"))
            return redirect(url_for("room_index"))

        if request.method == "POST":

            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")

            if not username or not password:
                flash("Vui lòng nhập tài khoản và mật khẩu.", "warning")
                return render_template("auth/login.html")

            user = User.query.filter_by(username=username).first()

            if (
                    user
                    and user.is_active
                    and check_password_hash(user.password_hash, password)
            ):
                login_user(user)

                flash(f"Xin chào {user.full_name}!", "success")

                next_url = (
                    request.args.get("next")
                    or request.form.get("next")
                )

                if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                    return redirect(next_url)

                if user.role == "customer":
                    return redirect(url_for("my_bookings"))

                return redirect(url_for("room_index"))

            flash("Tên đăng nhập hoặc mật khẩu không chính xác.", "danger")

        return render_template("auth/login.html")

    # ==========================================
    # ĐĂNG KÝ KHÁCH HÀNG
    # ==========================================
    @app.route("/auth/register", methods=["GET", "POST"])
    def auth_register():

        if current_user.is_authenticated:
            return redirect(url_for("room_index"))

        if request.method == "POST":

            full_name = request.form.get("full_name", "").strip()
            username = request.form.get("username", "").strip()
            phone = request.form.get("phone", "").strip()
            email = request.form.get("email", "").strip()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")

            try:
                if not all([full_name, username, phone, password, confirm_password]):
                    raise ValueError("Vui lòng nhập đầy đủ thông tin bắt buộc.")

                if len(full_name) > 120:
                    raise ValueError("Họ tên không được vượt quá 120 ký tự.")

                if len(username) > 80:
                    raise ValueError("Tên đăng nhập không được vượt quá 80 ký tự.")

                if not phone.isdigit() or not 9 <= len(phone) <= 12:
                    raise ValueError("Số điện thoại phải có từ 9 đến 12 chữ số.")

                if len(password) < 8:
                    raise ValueError("Mật khẩu phải có ít nhất 8 ký tự.")

                if password != confirm_password:
                    raise ValueError("Mật khẩu xác nhận không khớp.")

                if User.query.filter_by(username=username).first():
                    raise ValueError("Tên đăng nhập đã tồn tại.")

                # Tìm hồ sơ khách hàng theo số điện thoại
                customer = Customer.query.filter_by(phone=phone).first()

                if customer:
                    # Không cho phép liên kết hồ sơ đã có tài khoản
                    existing_user = User.query.filter_by(
                        customer_id=customer.id
                    ).first()

                    if existing_user:
                        raise ValueError(
                            "Số điện thoại này đã được đăng ký tài khoản."
                        )

                    customer.full_name = full_name

                    if email:
                        customer.email = email

                else:
                    customer = Customer(
                        full_name=full_name,
                        phone=phone,
                        email=email or None
                    )
                    db.session.add(customer)
                    db.session.flush()

                user = User(
                    full_name=full_name,
                    username=username,
                    password_hash=generate_password_hash(password),
                    role="customer",
                    customer_id=customer.id
                )

                db.session.add(user)
                db.session.commit()

                flash(
                    "Đăng ký tài khoản thành công. Vui lòng đăng nhập.",
                    "success"
                )

                return redirect(url_for("auth_login"))

            except ValueError as exc:
                db.session.rollback()
                flash(str(exc), "warning")

            except Exception:
                db.session.rollback()
                app.logger.exception("Lỗi đăng ký tài khoản khách hàng")
                flash("Đăng ký thất bại. Vui lòng thử lại.", "danger")

        return render_template("auth/register.html")

    # ==========================================
    # ĐĂNG XUẤT
    # ==========================================
    @app.route("/auth/logout", methods=["POST"])
    @login_required
    def auth_logout():

        logout_user()
        flash("Bạn đã đăng xuất thành công.", "success")

        return redirect(url_for("room_index"))

    # ==========================================
    # KHÁCH HÀNG XEM LỊCH SỬ ĐẶT PHÒNG
    # ==========================================
    @app.route("/my-bookings")
    @login_required
    def my_bookings():

        if current_user.role != "customer":
            flash("Chức năng này dành cho khách hàng.", "warning")
            return redirect(url_for("room_index"))

        if not current_user.customer_id:
            flash("Tài khoản chưa được liên kết hồ sơ khách hàng.", "danger")
            return redirect(url_for("room_index"))

        bookings = Booking.query.filter_by(
            customer_id=current_user.customer_id
        ).order_by(
            Booking.start_time.desc()
        ).all()

        return render_template(
            "customer/my_bookings.html",
            bookings=bookings
        )

    # ==========================================
    # LỖI KHÔNG ĐỦ QUYỀN
    # ==========================================
    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html"), 403