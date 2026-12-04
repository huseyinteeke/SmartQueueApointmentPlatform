"""User list and profile pages, owner / employee distinction."""
from flask import Blueprint, abort, render_template, request

from app.db import query

bp = Blueprint("users", __name__, url_prefix="/users")

ROLE_LABELS = {
    "admin":    ("Admin",    "danger"),
    "owner":    ("Owner",    "primary"),
    "employee": ("Employee", "success"),
    "customer": ("Customer", "secondary"),
}


@bp.route("/")
def list_users():
    role = request.args.get("role", "")

    sql = ("SELECT user_id, full_name, email, phone, role, is_active, created_at "
           "FROM users WHERE 1=1")
    params = []
    if role:
        sql += " AND role = %s"
        params.append(role)
    sql += " ORDER BY role, full_name"

    users = query(sql, params)
    return render_template("users/list.html", users=users,
                           role_labels=ROLE_LABELS, selected_role=role)


@bp.route("/<int:user_id>")
def detail(user_id):
    user = query(
        "SELECT user_id, full_name, email, phone, role, is_active, created_at "
        "FROM users WHERE user_id = %s",
        (user_id,), one=True)
    if user is None:
        abort(404)

    owner_info = None
    businesses = []
    employee_info = None
    employee_services = []

    if user["role"] == "owner":
        owner_info = query(
            "SELECT o.owner_id, o.company_title, o.tax_number, o.is_verified, o.verified_at "
            "FROM business_owners o WHERE o.user_id = %s",
            (user_id,), one=True)
        if owner_info:
            businesses = query(
                "SELECT business_id, name, category, city, is_active "
                "FROM businesses WHERE owner_id = %s ORDER BY name",
                (owner_info["owner_id"],))

    elif user["role"] == "employee":
        employee_info = query(
            "SELECT e.employee_id, e.job_title, e.hire_date, e.is_active, "
            "       b.business_id, b.name AS business_name, b.city "
            "FROM employees e "
            "JOIN businesses b ON b.business_id = e.business_id "
            "WHERE e.user_id = %s",
            (user_id,), one=True)
        if employee_info:
            employee_services = query(
                "SELECT s.service_id, s.name, s.duration_min, s.price, s.is_active "
                "FROM employee_services es "
                "JOIN services s ON s.service_id = es.service_id "
                "WHERE es.employee_id = %s ORDER BY s.name",
                (employee_info["employee_id"],))

    return render_template("users/detail.html",
                           u=user, owner_info=owner_info, businesses=businesses,
                           employee_info=employee_info, employee_services=employee_services,
                           role_labels=ROLE_LABELS)
