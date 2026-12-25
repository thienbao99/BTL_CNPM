from functools import wraps

from flask import (
    render_template, request, redirect,
    url_for, flash, abort
)
from flask_login import current_user
from werkzeug.security import generate_password_hash

from extensions import db
from models import User
from controllers.auth_utils import admin_required


def init_admin_routes(app):

    # Trang quản lý tài khoản
    @app.route("/admin", methods=["GET"])
    @admin_required
    def admin_index():
        keyword = request.args.get("keyword", "").strip()
        role_filter = request.args.get("role", "").strip()
        status_filter = request.args.get("status", "").strip()

        query = User.query

        if keyword:
            query = query.filter(
                db.or_(
                    User.username.ilike(f"%{keyword}%"),
                    User.full_name.ilike(f"%{keyword}%")
                )
            )

        if role_filter in ["admin", "staff", "customer"]:
            query = query.filter(User.role == role_filter)

        if status_filter == "active":
            query = query.filter(User.is_active.is_(True))
        elif status_filter == "locked":
            query = query.filter(User.is_active.is_(False))

        users = query.order_by(User.id.desc()).all()

        return render_template(
            "admin/index.html",
            users=users,
            keyword=keyword,
            role_filter=role_filter,
            status_filter=status_filter,
            total_users=User.query.count(),
            total_admins=User.query.filter_by(role="admin").count(),
            total_staff=User.query.filter_by(role="staff").count(),
            total_customers=User.query.filter_by(role="customer").count()
        )

    # Tạo tài khoản nhân viên hoặc Admin
    @app.route("/admin/users/create", methods=["POST"])
    @admin_required
    def admin_user_create():
        full_name = request.form.get("full_name", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "").strip().lower()

        if not full_name or not username or not password:
            flash("Vui lòng nhập đầy đủ thông tin tài khoản.", "warning")
            return redirect(url_for("admin_index"))

        if role not in ["staff", "admin"]:
            flash("Chỉ được tạo tài khoản Staff hoặc Admin.", "danger")
            return redirect(url_for("admin_index"))

        if len(password) < 6:
            flash("Mật khẩu phải có ít nhất 6 ký tự.", "warning")
            return redirect(url_for("admin_index"))

        if User.query.filter_by(username=username).first():
            flash("Tên đăng nhập đã tồn tại.", "danger")
            return redirect(url_for("admin_index"))

        user = User(
            full_name=full_name,
            username=username,
            password_hash=generate_password_hash(password),
            role=role,
            is_active=True
        )

        try:
            db.session.add(user)
            db.session.commit()
            flash("Tạo tài khoản thành công.", "success")
        except Exception:
            db.session.rollback()
            flash("Không thể tạo tài khoản. Vui lòng thử lại.", "danger")

        return redirect(url_for("admin_index"))

    # Chỉnh sửa tài khoản
    @app.route("/admin/users/<int:user_id>/edit", methods=["POST"])
    @admin_required
    def admin_user_edit(user_id):
        user = db.session.get(User, user_id)

        if not user:
            abort(404)

        full_name = request.form.get("full_name", "").strip()
        username = request.form.get("username", "").strip()
        new_password = request.form.get("password", "")
        new_role = request.form.get("role", "").strip().lower()

        if not full_name or not username:
            flash("Họ tên và tên đăng nhập không được để trống.", "warning")
            return redirect(url_for("admin_index"))

        if new_role not in ["admin", "staff", "customer"]:
            flash("Vai trò không hợp lệ.", "danger")
            return redirect(url_for("admin_index"))

        duplicate = User.query.filter(
            User.username == username,
            User.id != user.id
        ).first()

        if duplicate:
            flash("Tên đăng nhập đã được sử dụng.", "danger")
            return redirect(url_for("admin_index"))

        # Không cho Admin tự hạ quyền của chính mình
        if user.id == current_user.id and new_role != "admin":
            flash("Bạn không thể tự thay đổi quyền Admin của mình.", "warning")
            return redirect(url_for("admin_index"))

        # Không cho hạ quyền Admin cuối cùng đang hoạt động
        if user.role == "admin" and user.is_active and new_role != "admin":
            active_admins = User.query.filter_by(
                role="admin",
                is_active=True
            ).count()

            if active_admins <= 1:
                flash("Không thể hạ quyền Admin cuối cùng.", "warning")
                return redirect(url_for("admin_index"))

        if new_password and len(new_password) < 6:
            flash("Mật khẩu mới phải có ít nhất 6 ký tự.", "warning")
            return redirect(url_for("admin_index"))

        user.full_name = full_name
        user.username = username
        user.role = new_role

        if new_password:
            user.password_hash = generate_password_hash(new_password)

        try:
            db.session.commit()
            flash("Cập nhật tài khoản thành công.", "success")
        except Exception:
            db.session.rollback()
            flash("Không thể cập nhật tài khoản.", "danger")

        return redirect(url_for("admin_index"))

    # Khóa hoặc mở khóa tài khoản
    @app.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
    @admin_required
    def admin_user_toggle(user_id):
        user = db.session.get(User, user_id)

        if not user:
            abort(404)

        if user.id == current_user.id:
            flash("Bạn không thể khóa chính tài khoản đang đăng nhập.", "warning")
            return redirect(url_for("admin_index"))

        if user.role == "admin" and user.is_active:
            active_admins = User.query.filter_by(
                role="admin",
                is_active=True
            ).count()

            if active_admins <= 1:
                flash("Không thể khóa Admin cuối cùng đang hoạt động.", "warning")
                return redirect(url_for("admin_index"))

        user.is_active = not user.is_active

        try:
            db.session.commit()
            message = "đã mở khóa" if user.is_active else "đã khóa"
            flash(f"Tài khoản {user.username} {message}.", "success")
        except Exception:
            db.session.rollback()
            flash("Không thể thay đổi trạng thái tài khoản.", "danger")

        return redirect(url_for("admin_index"))