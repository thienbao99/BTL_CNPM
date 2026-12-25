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
    current_user
)

from werkzeug.security import check_password_hash

from models import User
from extensions import login_manager


def init_auth_routes(app):

    # Flask-Login tìm tài khoản đang đăng nhập từ session
    @login_manager.user_loader
    def load_user(user_id):
        try:
            return User.query.get(int(user_id))
        except (TypeError, ValueError):
            return None

    # Đăng nhập
    @app.route("/auth/login", methods=["GET", "POST"])
    def auth_login():

        if current_user.is_authenticated:
            return redirect(url_for("room_index"))

        if request.method == "POST":

            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")

            if not username or not password:
                flash("Vui lòng nhập đầy đủ tài khoản và mật khẩu.", "warning")
                return render_template("auth/login.html")

            user = User.query.filter_by(username=username).first()

            if user and check_password_hash(user.password_hash, password):

                login_user(user)

                flash(
                    f"Xin chào {user.full_name}!",
                    "success"
                )

                # Chỉ chuyển hướng về URL nội bộ an toàn
                next_url = request.args.get("next") or request.form.get("next")

                if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                    return redirect(next_url)

                return redirect(url_for("room_index"))

            flash("Tên đăng nhập hoặc mật khẩu không chính xác.", "danger")

        return render_template("auth/login.html")

    # Đăng xuất
    @app.route("/auth/logout", methods=["POST"])
    def auth_logout():

        if current_user.is_authenticated:
            logout_user()
            flash("Bạn đã đăng xuất thành công.", "success")

        return redirect(url_for("room_index"))

    # Trang báo lỗi không đủ quyền
    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html"), 403