from functools import wraps

from flask import abort
from flask_login import current_user, login_required


def role_required(*allowed_roles):
    """
    Chỉ cho phép người dùng đã đăng nhập
    và có role nằm trong danh sách được truy cập.
    """
    allowed_roles = {
        role.strip().lower()
        for role in allowed_roles
    }

    def decorator(view_function):

        @wraps(view_function)
        @login_required
        def wrapped_view(*args, **kwargs):

            user_role = (current_user.role or "").lower()

            if user_role not in allowed_roles:
                abort(403)

            return view_function(*args, **kwargs)

        return wrapped_view

    return decorator


def admin_required(view_function):
    """Chỉ Admin được truy cập."""
    return role_required("admin")(view_function)


def staff_or_admin_required(view_function):
    """Nhân viên và Admin được truy cập."""
    return role_required("staff", "admin")(view_function)