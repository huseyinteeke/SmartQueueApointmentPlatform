"""Admin panel (FR-07): platform statistics (Q-02), owner verification, account activation. Raw SQL only."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from app.auth import roles_required
from app.db import execute, query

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
    execute("UPDATE users SET is_active = %s WHERE user_id = %s", (active, user_id))
    flash("Account reactivated." if active else "Account deactivated.", "success")
    return redirect(url_for("users.detail", user_id=user_id))


@bp.route("/users/<int:user_id>/role", methods=["POST"])
@roles_required("admin")
def change_role(user_id):
    """FR-07: the admin changes a user's role."""
    user = query("SELECT user_id, role FROM users WHERE user_id = %s", (user_id,), one=True)
    if user is None:
        abort(404)

    new_role = request.form.get("role", "").strip()
    if new_role not in VALID_ROLES:
        flash("Invalid role.", "danger")
        return redirect(url_for("users.detail", user_id=user_id))

    if new_role == user["role"]:
        flash("User already has that role.", "info")
        return redirect(url_for("users.detail", user_id=user_id))

    # Promote to owner: also create business_owners row if missing
    if new_role == "owner":
        existing = query("SELECT owner_id FROM business_owners WHERE user_id = %s", (user_id,), one=True)
        if not existing:
            execute("INSERT INTO business_owners (user_id) VALUES (%s)", (user_id,))

    execute("UPDATE users SET role = %s WHERE user_id = %s", (new_role, user_id))
    flash(f"Role changed to '{new_role}'.", "success")
    return redirect(url_for("users.detail", user_id=user_id))
