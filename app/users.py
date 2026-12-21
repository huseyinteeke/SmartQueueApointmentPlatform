"""User list, profiles and profile management (FR-03)."""
import mysql.connector
from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from app.auth import login_required, roles_required
from app.db import execute, get_db, like_pattern, query
from app.employees import has_upcoming_appointments

bp = Blueprint("users", __name__, url_prefix="/users")

ROLE_LABELS = {
    "admin":    ("Admin",    "danger"),
    "owner":    ("Owner",    "primary"),
    "employee": ("Employee", "success"),
    "customer": ("Customer", "secondary"),
}


LIST_LIMIT = 200


def _require_self_or_admin(user_id):
    """Abort 403 unless the current user is the target user or an admin."""
    if g.user is None:
        abort(403)
    if g.user["role"] != "admin" and g.user["user_id"] != user_id:
        abort(403)


@bp.route("/")
@roles_required("admin")
def list_users():
    """FR-07: the admin searches users by name or e-mail and filters by role and status."""
    role   = request.args.get("role", "")
    status = request.args.get("status", "")
    search = request.args.get("q", "").strip()

    where = " WHERE 1=1"
    params = []
    if search:
        where += " AND (full_name LIKE %s OR email LIKE %s)"
        params += [like_pattern(search)] * 2
    if role in ROLE_LABELS:
        where += " AND role = %s"
        params.append(role)
    if status in ("active", "inactive"):
        where += " AND is_active = %s"
        params.append(status == "active")

    total = query("SELECT COUNT(*) AS total FROM users" + where, params, one=True)["total"]
    users = query(
        "SELECT user_id, full_name, email, phone, role, is_active, created_at FROM users" + where +
        " ORDER BY role, full_name, user_id LIMIT %s", params + [LIST_LIMIT])
    return render_template("users/list.html", users=users, total=total,
                           role_labels=ROLE_LABELS, selected_role=role,
                           selected_status=status, search=search)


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


# ── FR-03: Profile edit, password change and soft delete ──────────────────────

def _get_user_or_404(user_id):
    user = query(
        "SELECT u.user_id, u.full_name, u.email, u.phone, u.role, u.is_active, "
        "       o.owner_id, o.company_title, o.tax_number "
        "FROM users u LEFT JOIN business_owners o ON o.user_id = u.user_id "
        "WHERE u.user_id = %s",
        (user_id,), one=True)
    if user is None:
        abort(404)
    return user


@bp.route("/<int:user_id>/edit", methods=["GET", "POST"])
@login_required
def edit(user_id):
    """Edit the profile (FR-03); owners also edit company title and tax number (FR-04)."""
    _require_self_or_admin(user_id)
    user = _get_user_or_404(user_id)
    is_owner = user["role"] == "owner" and user["owner_id"] is not None

    if request.method == "POST":
        full_name     = request.form.get("full_name", "").strip()
        phone         = request.form.get("phone", "").strip() or None
        company_title = request.form.get("company_title", "").strip() or None
        tax_number    = request.form.get("tax_number", "").strip() or None

        errors = []
        if not full_name or len(full_name) > 100:
            errors.append("Full name is required and can be at most 100 characters.")
        if phone and len(phone) > 20:
            errors.append("Phone number can be at most 20 characters.")
        if is_owner:
            if not company_title or len(company_title) > 150:
                errors.append("Company title is required and can be at most 150 characters.")
            if tax_number and len(tax_number) > 20:
                errors.append("Tax number can be at most 20 characters.")

        if not errors:
            db = get_db()
            cur = db.cursor()
            try:
                cur.execute("UPDATE users SET full_name = %s, phone = %s WHERE user_id = %s",
                            (full_name, phone, user_id))
                if is_owner:
                    cur.execute("UPDATE business_owners SET company_title = %s, tax_number = %s WHERE owner_id = %s",
                                (company_title, tax_number, user["owner_id"]))
                db.commit()
            except mysql.connector.IntegrityError as error:
                db.rollback()
                if error.errno != 1062:
                    raise
                errors.append("That tax number is already registered to another owner.")
            finally:
                cur.close()

        if not errors:
            flash("Profile updated.", "success")
            return redirect(url_for("users.detail", user_id=user_id))
        for e in errors:
            flash(e, "danger")

    return render_template("users/edit.html", u=user, is_owner=is_owner,
                           form=request.form if request.method == "POST" else user)


@bp.route("/<int:user_id>/password", methods=["POST"])
@login_required
def change_password(user_id):
    """FR-03: users change their own password after entering the current one."""
    if g.user["user_id"] != user_id:
        abort(403)

    current = request.form.get("current_password", "")
    new     = request.form.get("new_password", "")
    row = query("SELECT password_hash FROM users WHERE user_id = %s", (user_id,), one=True)

    if not check_password_hash(row["password_hash"], current):
        flash("The current password is not correct.", "danger")
    elif len(new) < 8:
        flash("The new password must be at least 8 characters.", "danger")
    elif new != request.form.get("confirm_password", ""):
        flash("The new passwords do not match.", "danger")
    else:
        execute("UPDATE users SET password_hash = %s WHERE user_id = %s",
                (generate_password_hash(new), user_id))
        flash("Password changed.", "success")
        return redirect(url_for("users.detail", user_id=user_id))
    return redirect(url_for("users.edit", user_id=user_id))


@bp.route("/<int:user_id>/delete", methods=["POST"])
@login_required
def delete(user_id):
    """Soft delete: anonymise the row but keep it for appointment/queue history (FR-03)."""
    _require_self_or_admin(user_id)
    user = _get_user_or_404(user_id)

    error = None
    if user["role"] == "admin":
        error = "Admin accounts cannot be deleted."
    elif user["role"] == "owner" and query(
            "SELECT 1 FROM businesses WHERE owner_id = %s AND is_active = TRUE LIMIT 1",
            (user["owner_id"],), one=True):
        error = "This owner still has active businesses. Delete or deactivate them first."
    if error:
        flash(error, "danger")
        return redirect(url_for("users.detail", user_id=user_id))

    db = get_db()
    cur = db.cursor(buffered=True)
    try:
        cur.execute("SELECT employee_id FROM employees WHERE user_id = %s FOR UPDATE", (user_id,))
        employee = cur.fetchone()
        if employee and has_upcoming_appointments(cur, employee[0]):
            db.rollback()
            flash("This employee has upcoming confirmed appointments. "
                  "They must be rescheduled or cancelled first.", "danger")
            return redirect(url_for("users.detail", user_id=user_id))
        cur.execute(
            "UPDATE users "
            "SET full_name = 'Deleted user', "
            "    email     = CONCAT('deleted_', user_id, '@example.invalid'), "
            "    phone     = NULL, "
            "    is_active = FALSE "
            "WHERE user_id = %s",
            (user_id,))
        if employee:
            cur.execute("UPDATE employees SET is_active = FALSE WHERE employee_id = %s", (employee[0],))
        db.commit()
    except mysql.connector.Error:
        db.rollback()
        raise
    finally:
        cur.close()

    # If the deleted user is the one who is logged in, clear the session
    if g.user["user_id"] == user_id:
        session.clear()

    flash("Account deleted.", "info")
    return redirect(url_for("businesses.search"))
