"""User list, profiles and profile management (FR-03)."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from app.auth import login_required, roles_required
from app.db import execute, query

bp = Blueprint("users", __name__, url_prefix="/users")

ROLE_LABELS = {
    "admin":    ("Admin",    "danger"),
    "owner":    ("Owner",    "primary"),
    "employee": ("Employee", "success"),
    "customer": ("Customer", "secondary"),
}


def _require_self_or_admin(user_id):
    """Abort 403 unless the current user is the target user or an admin."""
    if g.user is None:
        abort(403)
    if g.user["role"] != "admin" and g.user["user_id"] != user_id:
        abort(403)


@bp.route("/")
@roles_required("admin")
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
@login_required
def detail(user_id):
    _require_self_or_admin(user_id)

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


# ── FR-03: Profile edit + soft delete ─────────────────────────────────────────

@bp.route("/<int:user_id>/edit", methods=["GET", "POST"])
@login_required
def edit(user_id):
    _require_self_or_admin(user_id)

    user = query(
        "SELECT user_id, full_name, email, phone, role, is_active "
        "FROM users WHERE user_id = %s",
        (user_id,), one=True)
    if user is None:
        abort(404)

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone     = request.form.get("phone", "").strip() or None

        if not full_name:
            flash("Full name is required.", "danger")
            return render_template("users/edit.html", u=user)

        execute(
            "UPDATE users SET full_name = %s, phone = %s WHERE user_id = %s",
            (full_name, phone, user_id))
        flash("Profile updated.", "success")
        return redirect(url_for("users.detail", user_id=user_id))

    return render_template("users/edit.html", u=user)


@bp.route("/<int:user_id>/delete", methods=["POST"])
@login_required
def delete(user_id):
    """Soft delete: anonymise the row but keep it for appointment/queue history (FR-03)."""
    _require_self_or_admin(user_id)

    user = query("SELECT user_id FROM users WHERE user_id = %s", (user_id,), one=True)
    if user is None:
        abort(404)

    execute(
        "UPDATE users "
        "SET full_name = 'Deleted user', "
        "    email     = CONCAT('deleted_', user_id, '@example.invalid'), "
        "    phone     = NULL, "
        "    is_active = FALSE "
        "WHERE user_id = %s",
        (user_id,))

    # If the deleted user is the one who is logged in, clear the session
    if g.user and g.user["user_id"] == user_id:
        from flask import session
        session.clear()

    flash("Account deleted.", "info")
    return redirect(url_for("businesses.search"))
