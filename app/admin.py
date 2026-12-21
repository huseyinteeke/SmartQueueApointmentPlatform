"""Admin panel (FR-07): platform statistics (Q-02), owner verification, account activation. Raw SQL only."""
import mysql.connector
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from app.auth import roles_required
from app.businesses import CATEGORY_LABELS
from app.db import execute, get_db, like_pattern, query
from app.employees import has_upcoming_appointments

bp = Blueprint("admin", __name__, url_prefix="/admin")

# Q-02 (sql/queries/q02_platform_statistics.sql), part 1: one summary row from scalar subqueries
_SUMMARY_SQL = """
SELECT (SELECT COUNT(*) FROM users)                                     AS total_users,
       (SELECT COUNT(*) FROM users WHERE is_active = TRUE)              AS active_users,
       (SELECT COUNT(*) FROM business_owners WHERE is_verified = TRUE)  AS verified_owners,
       (SELECT COUNT(*) FROM business_owners WHERE is_verified = FALSE) AS pending_owners,
       (SELECT COUNT(*) FROM businesses WHERE is_active = TRUE)         AS active_businesses,
       (SELECT COUNT(*) FROM appointments)                              AS total_appointments
"""

# Q-02 part 2: users per role
_ROLES_SQL = """
SELECT role,
       COUNT(*)              AS users,
       SUM(is_active = TRUE) AS active
FROM users
GROUP BY role
ORDER BY users DESC
"""

# Q-02 part 3: appointments per month and status
_MONTHLY_SQL = """
SELECT DATE_FORMAT(appointment_date, '%Y-%m') AS month,
       COUNT(*)                                AS appointments,
       SUM(status = 'completed')               AS completed,
       SUM(status = 'confirmed')               AS confirmed,
       SUM(status = 'cancelled')               AS cancelled,
       SUM(status = 'no_show')                 AS no_show
FROM appointments
GROUP BY DATE_FORMAT(appointment_date, '%Y-%m')
ORDER BY month
"""

# Q-11: owner reply rate and average reply time per service
_REPLY_RATE_SQL = """
SELECT s.service_id,
       s.name                                                                AS service_name,
       b.name                                                                AS business_name,
       COUNT(r.review_id)                                                    AS total_reviews,
       SUM(CASE WHEN r.owner_reply IS NOT NULL THEN 1 ELSE 0 END)           AS replied_reviews,
       ROUND(
           SUM(CASE WHEN r.owner_reply IS NOT NULL THEN 1 ELSE 0 END)
           * 100.0 / COUNT(r.review_id), 2
       )                                                                     AS reply_rate_pct,
       ROUND(AVG(TIMESTAMPDIFF(HOUR, r.created_at, r.replied_at)), 2)       AS avg_reply_hours
FROM reviews r
JOIN appointments a     ON a.appointment_id = r.appointment_id
JOIN services s         ON s.service_id     = a.service_id
JOIN businesses b       ON b.business_id    = s.business_id
GROUP BY s.service_id, s.name, b.name
HAVING total_reviews > 0
ORDER BY reply_rate_pct ASC, total_reviews DESC
LIMIT 50
"""

VALID_ROLES = ("admin", "owner", "employee", "customer")


@bp.route("/")
@roles_required("admin")
def stats():
    """Q-02: platform statistics for the admin (FR-07)."""
    summary = query(_SUMMARY_SQL, one=True)
    roles = query(_ROLES_SQL)
    monthly = query(_MONTHLY_SQL)
    return render_template("admin/stats.html", summary=summary, roles=roles, monthly=monthly)


@bp.route("/reply-rates")
@roles_required("admin")
def reply_rates():
    """Q-11: owner reply rate and average reply time per service (FR-28)."""
    rows = query(_REPLY_RATE_SQL)
    return render_template("admin/reply_rates.html", rows=rows)


@bp.route("/owners")
@roles_required("admin")
def owners():
    """Business owners, pending verification first (FR-07)."""
    status = request.args.get("status", "pending")
    sql = ("SELECT o.owner_id, o.company_title, o.tax_number, o.is_verified, o.verified_at, o.created_at, "
           "       u.user_id, u.full_name, u.email, u.is_active, "
           "       (SELECT COUNT(*) FROM businesses b WHERE b.owner_id = o.owner_id) AS business_count "
           "FROM business_owners o "
           "JOIN users u ON u.user_id = o.user_id")
    if status == "pending":
        sql += " WHERE o.is_verified = FALSE"
    elif status == "verified":
        sql += " WHERE o.is_verified = TRUE"
    sql += " ORDER BY o.is_verified, o.created_at"
    return render_template("admin/owners.html", owners=query(sql), status=status)


@bp.route("/owners/<int:owner_id>/verify", methods=["POST"])
@roles_required("admin")
def verify_owner(owner_id):
    """FR-07: the admin verifies a business owner."""
    owner = query("SELECT owner_id, is_verified FROM business_owners WHERE owner_id = %s", (owner_id,), one=True)
    if owner is None:
        abort(404)
    if owner["is_verified"]:
        flash("This owner is already verified.", "info")
    else:
        execute("UPDATE business_owners SET is_verified = TRUE, verified_at = NOW() WHERE owner_id = %s",
                (owner_id,))
        flash("Owner verified.", "success")
    return redirect(url_for("admin.owners", status=request.form.get("status", "pending")))


@bp.route("/businesses")
@roles_required("admin")
def businesses():
    """FR-07: all businesses, including inactive ones; search by business or owner name."""
    search = request.args.get("q", "").strip()
    status = request.args.get("status", "all")
    sql = ("SELECT b.business_id, b.name, b.category, b.city, b.is_active, "
           "       u.user_id AS owner_user_id, u.full_name AS owner_name, o.is_verified "
           "FROM businesses b "
           "JOIN business_owners o ON o.owner_id = b.owner_id "
           "JOIN users u ON u.user_id = o.user_id WHERE 1=1")
    params = []
    if search:
        sql += " AND (b.name LIKE %s OR u.full_name LIKE %s)"
        params += [like_pattern(search)] * 2
    if status in ("active", "inactive"):
        sql += " AND b.is_active = %s"
        params.append(status == "active")
    sql += " ORDER BY b.is_active, b.name"
    return render_template("admin/businesses.html", businesses=query(sql, params),
                           categories=CATEGORY_LABELS, search=search, status=status)


@bp.route("/businesses/<int:business_id>/active", methods=["POST"])
@roles_required("admin")
def set_business_active(business_id):
    """FR-07: the admin deactivates or reactivates a business."""
    business = query("SELECT business_id, name FROM businesses WHERE business_id = %s", (business_id,), one=True)
    if business is None:
        abort(404)
    active = request.form.get("active") == "1"
    execute("UPDATE businesses SET is_active = %s WHERE business_id = %s", (active, business_id))
    flash(f"'{business['name']}' {'reactivated' if active else 'deactivated'}.", "success")
    return redirect(url_for("admin.businesses", q=request.form.get("q", ""),
                            status=request.form.get("status", "all")))


@bp.route("/users/<int:user_id>/active", methods=["POST"])
@roles_required("admin")
def set_user_active(user_id):
    """FR-07: the admin deactivates or reactivates an account. Rows are never deleted (NFR-03)."""
    user = query("SELECT user_id, role, email FROM users WHERE user_id = %s", (user_id,), one=True)
    if user is None:
        abort(404)
    if user["role"] == "admin":
        flash("Admin accounts cannot be deactivated here.", "danger")
        return redirect(url_for("users.detail", user_id=user_id))
    if user["email"].endswith("@example.invalid"):
        flash("This account was deleted by its user and cannot be reactivated.", "danger")
        return redirect(url_for("users.detail", user_id=user_id))

    active = request.form.get("active") == "1"
    db = get_db()
    cur = db.cursor(buffered=True)
    try:
        if not active and _employee_is_booked(cur, user_id):
            db.rollback()
            flash("This employee has upcoming confirmed appointments. "
                  "They must be rescheduled or cancelled first.", "danger")
        else:
            cur.execute("UPDATE users SET is_active = %s WHERE user_id = %s", (active, user_id))
            db.commit()
            flash("Account reactivated." if active else "Account deactivated.", "success")
    except mysql.connector.Error:
        db.rollback()
        raise
    finally:
        cur.close()
    return redirect(url_for("users.detail", user_id=user_id))


def _employee_is_booked(cursor, user_id):
    """Lock the employee row of this user, if any, and check for upcoming confirmed appointments."""
    cursor.execute("SELECT employee_id FROM employees WHERE user_id = %s FOR UPDATE", (user_id,))
    employee = cursor.fetchone()
    return employee is not None and has_upcoming_appointments(cursor, employee[0])


def _role_change_error(cursor, user, new_role):
    """Return why the role cannot change, or None. Keeps users, owners and employees consistent."""
    user_id = user["user_id"]
    if user["role"] == "admin":
        return "The role of an admin account cannot be changed here."
    if not user["is_active"]:
        return "Reactivate the account before changing its role."
    if user["role"] == "owner":
        cursor.execute(
            "SELECT 1 FROM businesses b JOIN business_owners o ON o.owner_id = b.owner_id "
            "WHERE o.user_id = %s AND b.is_active = TRUE LIMIT 1", (user_id,))
        if cursor.fetchone():
            return "This owner still has active businesses. Deactivate them first."
    if user["role"] == "employee" and _employee_is_booked(cursor, user_id):
        return "This employee has upcoming confirmed appointments."
    if user["role"] == "customer":
        cursor.execute(
            "SELECT 1 FROM appointments WHERE customer_id = %s AND status = 'confirmed' "
            "AND TIMESTAMP(appointment_date, start_time) > CURRENT_TIMESTAMP LIMIT 1", (user_id,))
        if cursor.fetchone():
            return "This customer has upcoming confirmed appointments."
    if new_role == "employee":
        cursor.execute("SELECT 1 FROM employees WHERE user_id = %s", (user_id,))
        if cursor.fetchone() is None:
            return ("An employee must belong to a business. "
                    "Add the employee on the Manage Employees page of the business.")
    return None


@bp.route("/users/<int:user_id>/role", methods=["POST"])
@roles_required("admin")
def change_role(user_id):
    """FR-07: the admin changes a user's role together with the matching owner or employee record."""
    user = query("SELECT user_id, role, is_active FROM users WHERE user_id = %s", (user_id,), one=True)
    if user is None:
        abort(404)

    new_role = request.form.get("role", "").strip()
    if new_role not in VALID_ROLES:
        flash("Invalid role.", "danger")
        return redirect(url_for("users.detail", user_id=user_id))

    if new_role == user["role"]:
        flash("User already has that role.", "info")
        return redirect(url_for("users.detail", user_id=user_id))

    db = get_db()
    cur = db.cursor(buffered=True)
    try:
        error = _role_change_error(cur, user, new_role)
        if error:
            db.rollback()
            flash(error, "danger")
        else:
            if new_role == "owner":
                # keep an existing owner profile, otherwise create an empty one
                cur.execute("SELECT owner_id FROM business_owners WHERE user_id = %s", (user_id,))
                if cur.fetchone() is None:
                    cur.execute("INSERT INTO business_owners (user_id) VALUES (%s)", (user_id,))
            cur.execute("UPDATE employees SET is_active = %s WHERE user_id = %s",
                        (new_role == "employee", user_id))
            cur.execute("UPDATE users SET role = %s WHERE user_id = %s", (new_role, user_id))
            db.commit()
            flash(f"Role changed to '{new_role}'.", "success")
    except mysql.connector.Error:
        db.rollback()
        raise
    finally:
        cur.close()
    return redirect(url_for("users.detail", user_id=user_id))
