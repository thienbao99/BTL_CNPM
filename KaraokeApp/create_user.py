from getpass import getpass
from werkzeug.security import generate_password_hash

from main import app
from extensions import db
from models import User

with app.app_context():
    full_name = input("Ho ten: ").strip()
    username = input("Ten dang nhap: ").strip()
    password = getpass("Mat khau: ")
    confirm = getpass("Nhap lai mat khau: ")

    if not full_name or not username or not password:
        print("Khong duoc de trong thong tin.")
        raise SystemExit

    if password != confirm:
        print("Mat khau khong khop.")
        raise SystemExit

    role = input("Quyen (admin/staff): ").strip().lower()

    if role not in ("admin", "staff"):
        print("Quyen khong hop le.")
        raise SystemExit

    user = User.query.filter_by(username=username).first()

    if user:
        print("Ten dang nhap da ton tai.")
        raise SystemExit

    user = User(
        full_name=full_name,
        username=username,
        password_hash=generate_password_hash(password),
        role=role
    )

    db.session.add(user)
    db.session.commit()

    print("Tao tai khoan thanh cong!")
    print("Username:", username)
    print("Role:", role)
