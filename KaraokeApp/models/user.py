from datetime import datetime
from flask_login import UserMixin
from extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), nullable=False, default="staff")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    # Liên kết tài khoản với hồ sơ khách hàng
    customer_id = db.Column(
        db.Integer,
        db.ForeignKey("customers.id", ondelete="SET NULL"),
        unique=True,
        nullable=True
    )

    customer = db.relationship(
        "Customer",
        foreign_keys=[customer_id],
        backref=db.backref("user_account", uselist=False)
    )

    @property
    def is_admin(self):
        return self.role.lower() == "admin"

    @property
    def is_staff(self):
        return self.role.lower() == "staff"

    @property
    def is_customer(self):
        return self.role.lower() == "customer"