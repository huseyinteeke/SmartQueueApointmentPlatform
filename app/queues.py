"""Virtual queues, live ticket status, employee desk and queue statistics (FR-29 to FR-35), raw SQL only."""
from datetime import date

import mysql.connector
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from app.auth import login_required, roles_required
from app.db import execute, get_db, query

bp = Blueprint("queues", __name__)

# Q-09 (sql/queries/q09_queue_position_wait_time.sql): position and estimated wait time for one entry
_TICKET_STATUS_SQL = """
SELECT e.entry_id, e.queue_id, e.customer_id, e.ticket_no, e.status,
       e.joined_at, e.called_at, e.served_at,
       u.full_name AS customer_name,
       emp_u.full_name AS served_by_name,
       q.business_id, q.queue_date, q.status AS queue_status, q.avg_service_min,
       b.name AS business_name,
       COALESCE(s.name, 'All services') AS service_name,
       (SELECT COUNT(*)
        FROM queue_entries e2
        WHERE e2.queue_id = e.queue_id
          AND e2.status = 'waiting'
          AND e2.ticket_no < e.ticket_no) AS people_ahead,
       (SELECT COUNT(*)
        FROM queue_entries e2
        WHERE e2.queue_id = e.queue_id
          AND e2.status = 'waiting'
          AND e2.ticket_no < e.ticket_no) + 1 AS queue_position,
       (SELECT COUNT(*)
        FROM queue_entries e2
        WHERE e2.queue_id = e.queue_id
          AND e2.status = 'waiting'
          AND e2.ticket_no < e.ticket_no) * q.avg_service_min AS estimated_wait_min,
       (SELECT MAX(e3.ticket_no)
        FROM queue_entries e3
        WHERE e3.queue_id = e.queue_id
          AND e3.status = 'called') AS serving_ticket
FROM queue_entries e
JOIN queues q           ON q.queue_id = e.queue_id
JOIN businesses b       ON b.business_id = q.business_id
JOIN users u            ON u.user_id = e.customer_id
LEFT JOIN services s    ON s.service_id = q.service_id
LEFT JOIN employees emp ON emp.employee_id = e.served_by
LEFT JOIN users emp_u   ON emp_u.user_id = emp.user_id
WHERE e.entry_id = %s
"""


def _get_business_or_404(business_id):
    biz = query(
        "SELECT b.business_id, b.owner_id, b.name, b.category, b.city, b.address, b.phone, b.is_active, "
        "       u.full_name AS owner_name "
        "FROM businesses b "
        "JOIN business_owners o ON o.owner_id = b.owner_id "
        "JOIN users u ON u.user_id = o.user_id "
        "WHERE b.business_id = %s",
        (business_id,),
        one=True,
    )
    if biz is None:
        abort(404)
    return biz


def _can_manage_business(business_id):
    """Return True if g.user is an admin or the owner of business_id."""
    if g.user is None:
        return False
    if g.user["role"] == "admin":
        return True
    if g.user["role"] == "owner":
        row = query(
            "SELECT 1 AS ok "
            "FROM businesses b "
            "JOIN business_owners o ON o.owner_id = b.owner_id "
            "WHERE b.business_id = %s AND o.user_id = %s",
            (business_id, g.user["user_id"]),
            one=True,
        )
        return row is not None
    return False


def _get_employee_for_business(business_id):
    """Return active employee_id if g.user is an active employee at business_id, else None."""
    if g.user is None or g.user["role"] != "employee":
        return None
    row = query(
        "SELECT e.employee_id "
        "FROM employees e "
        "JOIN users u ON u.user_id = e.user_id "
        "WHERE e.user_id = %s AND e.business_id = %s "
        "  AND e.is_active = TRUE AND u.is_active = TRUE",
        (g.user["user_id"], business_id),
        one=True,
    )
    return row["employee_id"] if row else None


def _can_serve_business(business_id):
    """Return True if g.user may operate the employee desk for business_id."""
    return _can_manage_business(business_id) or _get_employee_for_business(business_id) is not None


def _user_accessible_business_ids():
    """Return (managed_ids, staff_ids) sets for the currently logged-in user (avoids N+1 checks in index)."""
    if g.user is None:
        return set(), set()
    role = g.user["role"]
    if role == "admin":
        all_ids = {r["business_id"] for r in query("SELECT business_id FROM businesses")}
        return all_ids, all_ids
    if role == "owner":
        rows = query(
            "SELECT b.business_id "
            "FROM businesses b "
            "JOIN business_owners o ON o.owner_id = b.owner_id "
            "WHERE o.user_id = %s",
            (g.user["user_id"],),
        )
        ids = {r["business_id"] for r in rows}
        return ids, ids
    if role == "employee":
        rows = query(
            "SELECT e.business_id "
            "FROM employees e "
            "JOIN users u ON u.user_id = e.user_id "
            "WHERE e.user_id = %s AND e.is_active = TRUE AND u.is_active = TRUE",
            (g.user["user_id"],),
        )
        return set(), {r["business_id"] for r in rows}
    return set(), set()


# ── Public routes (FR-34) ─────────────────────────────────────────────────────

@bp.route("/queues/")
def index():
    """Overview of currently open queues across all businesses (FR-34)."""
    open_queues = query(
        "SELECT q.queue_id, q.business_id, b.name AS business_name, b.city, "
        "       COALESCE(s.name, 'All services') AS service_name, "
        "       q.queue_date, q.max_capacity, q.avg_service_min, q.status, "
        "       COUNT(qe.entry_id) AS total_entries, "
        "       COALESCE(SUM(qe.status = 'waiting'), 0) AS waiting_count, "
        "       MAX(CASE WHEN qe.status = 'called' THEN qe.ticket_no END) AS serving_ticket "
        "FROM queues q "
        "JOIN businesses b ON b.business_id = q.business_id "
        "LEFT JOIN services s ON s.service_id = q.service_id "
        "LEFT JOIN queue_entries qe ON qe.queue_id = q.queue_id "
        "WHERE q.status = 'open' AND q.queue_date >= CURRENT_DATE AND b.is_active = TRUE "
        "GROUP BY q.queue_id, q.business_id, b.name, b.city, s.name, "
        "         q.queue_date, q.max_capacity, q.avg_service_min, q.status "
        "ORDER BY q.queue_date DESC, b.city, b.name"
    )
    businesses_with_queues = query(
        "SELECT b.business_id, b.name, b.city, "
        "       COUNT(DISTINCT q.queue_id) AS queue_count, "
        "       SUM(CASE WHEN q.status = 'open' AND q.queue_date >= CURRENT_DATE THEN 1 ELSE 0 END) AS open_count "
        "FROM businesses b "
        "JOIN queues q ON q.business_id = b.business_id "
        "WHERE b.is_active = TRUE "
        "GROUP BY b.business_id, b.name, b.city "
        "ORDER BY open_count DESC, b.city, b.name"
    )
    managed_ids, staff_ids = _user_accessible_business_ids()
    return render_template(
        "queues/index.html",
        open_queues=open_queues,
        businesses=businesses_with_queues,
        managed_ids=managed_ids,
        staff_ids=staff_ids,
    )


@bp.route("/businesses/<int:business_id>/queues")
def public_display(business_id):
    """Public queue display for a business: serving ticket, waiting count, join action (FR-30, FR-34, NFR-14)."""
    business = _get_business_or_404(business_id)
    can_manage = _can_manage_business(business_id)
    can_serve = _can_serve_business(business_id)

    queues = query(
        "SELECT q.queue_id, q.queue_date, q.max_capacity, "
        "       IF(q.queue_date < CURRENT_DATE, 'closed', q.status) AS status, q.avg_service_min, "
        "       COALESCE(s.name, 'All services') AS service_name, "
        "       COUNT(qe.entry_id) AS total_entries, "
        "       COALESCE(SUM(qe.status = 'waiting'), 0) AS waiting_count, "
        "       COALESCE(SUM(qe.status = 'served'), 0) AS served_count, "
        "       MAX(CASE WHEN qe.status = 'called' THEN qe.ticket_no END) AS serving_ticket "
        "FROM queues q "
        "LEFT JOIN services s ON s.service_id = q.service_id "
        "LEFT JOIN queue_entries qe ON qe.queue_id = q.queue_id "
        "WHERE q.business_id = %s "
        "GROUP BY q.queue_id, q.queue_date, q.max_capacity, q.status, q.avg_service_min, s.name "
        "ORDER BY (q.status = 'open' AND q.queue_date >= CURRENT_DATE) DESC, q.queue_date DESC, q.queue_id DESC "
        "LIMIT 20",
        (business_id,),
    )
    open_queues = [q for q in queues if q["status"] == "open"]
    closed_queues = [q for q in queues if q["status"] != "open"]

    # Map queue_id -> active entry for logged-in customer (if any)
    my_entries_by_queue = {}
    if g.user and g.user["role"] == "customer" and open_queues:
        open_ids = [q["queue_id"] for q in open_queues]
        placeholders = ",".join(["%s"] * len(open_ids))
        my_rows = query(
            f"SELECT entry_id, queue_id, ticket_no, status "
            f"FROM queue_entries "
            f"WHERE queue_id IN ({placeholders}) AND customer_id = %s "
            f"  AND status IN ('waiting', 'called')",
            tuple(open_ids) + (g.user["user_id"],),
        )
        my_entries_by_queue = {r["queue_id"]: r for r in my_rows}

    # Public board entries: only ticket_no and status for guests/customers (NFR-03 privacy);
    # business staff/owner/admin also see customer names.
    waiting_entries = []
    if open_queues:
        open_ids = [q["queue_id"] for q in open_queues]
        placeholders = ",".join(["%s"] * len(open_ids))
        waiting_entries = query(
            f"SELECT qe.entry_id, qe.queue_id, qe.customer_id, qe.ticket_no, qe.status, qe.joined_at, "
            f"       u.full_name AS customer_name "
            f"FROM queue_entries qe "
            f"JOIN users u ON u.user_id = qe.customer_id "
            f"WHERE qe.queue_id IN ({placeholders}) AND qe.status IN ('waiting', 'called') "
            f"ORDER BY qe.queue_id, qe.ticket_no ASC",
            tuple(open_ids),
        )

    return render_template(
        "queues/display.html",
        b=business,
        open_queues=open_queues,
        closed_queues=closed_queues,
        waiting_entries=waiting_entries,
        my_entries_by_queue=my_entries_by_queue,
        can_manage=can_manage,
        can_serve=can_serve,
    )


# ── Customer routes (FR-30, FR-31, FR-32) ─────────────────────────────────────

@bp.route("/queues/my-tickets")
@roles_required("customer")
def my_tickets():
    """List the logged-in customer's active and recent queue entries (FR-31, FR-32)."""
    entries = query(
        "SELECT e.entry_id, e.queue_id, e.ticket_no, e.status, e.joined_at, e.called_at, e.served_at, "
        "       q.business_id, q.queue_date, q.avg_service_min, "
        "       b.name AS business_name, b.city, "
        "       COALESCE(s.name, 'All services') AS service_name, "
        "       (SELECT COUNT(*) FROM queue_entries e2 "
        "        WHERE e2.queue_id = e.queue_id AND e2.status = 'waiting' "
        "          AND e2.ticket_no < e.ticket_no) AS people_ahead "
        "FROM queue_entries e "
        "JOIN queues q ON q.queue_id = e.queue_id "
        "JOIN businesses b ON b.business_id = q.business_id "
        "LEFT JOIN services s ON s.service_id = q.service_id "
        "WHERE e.customer_id = %s "
        "ORDER BY (e.status IN ('waiting', 'called')) DESC, e.joined_at DESC "
        "LIMIT 50",
        (g.user["user_id"],),
    )
    return render_template("queues/my_tickets.html", entries=entries)


@bp.route("/queues/<int:queue_id>/join", methods=["POST"])
@roles_required("customer")
def join_queue(queue_id):
    """Customer joins an open queue that is not full and receives a unique ticket_no (FR-30, NFR-13)."""
    customer_id = g.user["user_id"]

    db = get_db()
    # Close the implicit read-only transaction opened by load_logged_in_user()
    # so InnoDB takes a fresh snapshot only AFTER acquiring the queues FOR UPDATE lock.
    db.rollback()
    cursor = db.cursor(dictionary=True, buffered=True)
    try:
        # Lock the queue row so concurrent joins never collide on ticket_no or exceed max_capacity (NFR-13)
        cursor.execute(
            "SELECT q.queue_id, q.business_id, q.status, q.max_capacity, "
            "       q.queue_date < CURRENT_DATE AS is_past, b.is_active AS business_active "
            "FROM queues q "
            "JOIN businesses b ON b.business_id = q.business_id "
            "WHERE q.queue_id = %s "
            "FOR UPDATE",
            (queue_id,),
        )
        q = cursor.fetchone()
        if q is None:
            db.rollback()
            abort(404)

        if not q["business_active"]:
            db.rollback()
            flash("This business is currently inactive.", "warning")
            return redirect(url_for("queues.index"))

        if q["status"] != "open" or q["is_past"]:
            db.rollback()
            flash("This queue is currently closed.", "warning")
            return redirect(url_for("queues.public_display", business_id=q["business_id"]))

        cursor.execute(
            "SELECT entry_id, ticket_no FROM queue_entries "
            "WHERE queue_id = %s AND customer_id = %s AND status IN ('waiting', 'called') "
            "LIMIT 1",
            (queue_id, customer_id),
        )
        existing = cursor.fetchone()
        if existing is not None:
            db.rollback()
            flash(f"You already hold active ticket #{existing['ticket_no']} in this queue.", "info")
            return redirect(url_for("queues.ticket_status", entry_id=existing["entry_id"]))

        cursor.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(MAX(ticket_no), 0) AS max_ticket "
            "FROM queue_entries "
            "WHERE queue_id = %s",
            (queue_id,),
        )
        agg = cursor.fetchone()
        if agg["cnt"] >= q["max_capacity"]:
            db.rollback()
            flash("This queue has reached its maximum capacity.", "warning")
            return redirect(url_for("queues.public_display", business_id=q["business_id"]))

        next_ticket = agg["max_ticket"] + 1
        cursor.execute(
            "INSERT INTO queue_entries (queue_id, customer_id, ticket_no, status) "
            "VALUES (%s, %s, %s, 'waiting')",
            (queue_id, customer_id, next_ticket),
        )
        entry_id = cursor.lastrowid
        db.commit()
        flash(f"Joined queue! Your ticket number is #{next_ticket}.", "success")
        return redirect(url_for("queues.ticket_status", entry_id=entry_id))
    except mysql.connector.Error:
        db.rollback()
        raise
    finally:
        cursor.close()


@bp.route("/queues/entries/<int:entry_id>")
@login_required
def ticket_status(entry_id):
    """Customer's current position and estimated waiting time using Q-09 (FR-31, NFR-14, NFR-15)."""
    entry = query(_TICKET_STATUS_SQL, (entry_id,), one=True)
    if entry is None:
        abort(404)

    is_own_ticket = entry["customer_id"] == g.user["user_id"]
    if not is_own_ticket and not _can_serve_business(entry["business_id"]):
        abort(403)

    return render_template("queues/ticket.html", entry=entry, is_own_ticket=is_own_ticket)


@bp.route("/queues/entries/<int:entry_id>/leave", methods=["POST"])
@roles_required("customer")
def leave_queue(entry_id):
    """Customer leaves a queue before being called (FR-32)."""
    entry = query(
        "SELECT entry_id, customer_id, status FROM queue_entries WHERE entry_id = %s",
        (entry_id,),
        one=True,
    )
    if entry is None:
        abort(404)
    if entry["customer_id"] != g.user["user_id"]:
        abort(403)
    if entry["status"] != "waiting":
        flash("Only waiting tickets can leave the queue.", "warning")
        return redirect(url_for("queues.ticket_status", entry_id=entry_id))

    execute(
        "UPDATE queue_entries SET status = 'left' "
        "WHERE entry_id = %s AND customer_id = %s AND status = 'waiting'",
        (entry_id, g.user["user_id"]),
    )
    flash("You have left the queue.", "info")
    return redirect(url_for("queues.ticket_status", entry_id=entry_id))


# ── Owner queue management & statistics (FR-29, FR-35) ────────────────────────

@bp.route("/businesses/<int:business_id>/queues/manage", methods=["GET", "POST"])
@roles_required("owner", "admin")
def manage_queues(business_id):
    """Owner creates, edits, opens/closes, or deletes daily queues (FR-29)."""
    business = _get_business_or_404(business_id)
    if not _can_manage_business(business_id):
        abort(403)

    services = query(
        "SELECT service_id, name, duration_min "
        "FROM services "
        "WHERE business_id = %s AND is_active = TRUE "
        "ORDER BY name",
        (business_id,),
    )

    if request.method == "POST":
        queue_date = request.form.get("queue_date", "").strip() or date.today().isoformat()
        service_id_raw = request.form.get("service_id", "").strip()
        max_capacity_raw = request.form.get("max_capacity", "").strip()
        avg_service_raw = request.form.get("avg_service_min", "").strip()
        status = request.form.get("status", "open").strip()

        errors = []
        try:
            date.fromisoformat(queue_date)
        except ValueError:
            errors.append("Queue date must be a valid YYYY-MM-DD date.")

        service_id = None
        if service_id_raw:
            if not service_id_raw.isdigit():
                errors.append("Invalid service selection.")
            else:
                service_id = int(service_id_raw)
                svc_ok = query(
                    "SELECT service_id FROM services WHERE service_id = %s AND business_id = %s",
                    (service_id, business_id),
                    one=True,
                )
                if svc_ok is None:
                    errors.append("Selected service does not belong to this business.")

        try:
            max_capacity = int(max_capacity_raw)
            if max_capacity <= 0 or max_capacity > 32767:
                errors.append("Max capacity must be a positive number.")
        except ValueError:
            errors.append("Max capacity must be a whole number.")
            max_capacity = 0

        try:
            avg_service_min = int(avg_service_raw)
            if avg_service_min <= 0 or avg_service_min > 32767:
                errors.append("Average service time must be a positive number of minutes.")
        except ValueError:
            errors.append("Average service time must be a whole number.")
            avg_service_min = 0

        if status not in ("open", "closed"):
            errors.append("Status must be either open or closed.")

        if errors:
            for err in errors:
                flash(err, "danger")
        else:
            execute(
                "INSERT INTO queues (business_id, service_id, queue_date, max_capacity, status, avg_service_min) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (business_id, service_id, queue_date, max_capacity, status, avg_service_min),
            )
            flash("Daily queue created.", "success")
            return redirect(url_for("queues.manage_queues", business_id=business_id))

    queues = query(
        "SELECT q.queue_id, q.queue_date, q.max_capacity, q.status, q.avg_service_min, q.created_at, "
        "       COALESCE(s.name, 'All services') AS service_name, "
        "       COUNT(qe.entry_id) AS total_entries, "
        "       COALESCE(SUM(qe.status = 'waiting'), 0) AS waiting_count, "
        "       COALESCE(SUM(qe.status = 'served'), 0) AS served_count "
        "FROM queues q "
        "LEFT JOIN services s ON s.service_id = q.service_id "
        "LEFT JOIN queue_entries qe ON qe.queue_id = q.queue_id "
        "WHERE q.business_id = %s "
        "GROUP BY q.queue_id, q.queue_date, q.max_capacity, q.status, q.avg_service_min, q.created_at, s.name "
        "ORDER BY q.queue_date DESC, q.queue_id DESC",
        (business_id,),
    )
    return render_template(
        "queues/manage.html",
        b=business,
        services=services,
        queues=queues,
        today=date.today().isoformat(),
    )


@bp.route("/queues/<int:queue_id>/update", methods=["POST"])
@roles_required("owner", "admin")
def update_queue(queue_id):
    """Owner updates queue status, max_capacity, or avg_service_min (FR-29)."""
    q = query(
        "SELECT queue_id, business_id, status, max_capacity, avg_service_min "
        "FROM queues WHERE queue_id = %s",
        (queue_id,),
        one=True,
    )
    if q is None:
        abort(404)
    if not _can_manage_business(q["business_id"]):
        abort(403)

    action = request.form.get("action", "edit")
    if action == "toggle":
        new_status = "closed" if q["status"] == "open" else "open"
        execute("UPDATE queues SET status = %s WHERE queue_id = %s", (new_status, queue_id))
        flash(f"Queue #{queue_id} is now {new_status}.", "success")
    else:
        try:
            max_capacity = int(request.form.get("max_capacity", q["max_capacity"]))
            avg_service_min = int(request.form.get("avg_service_min", q["avg_service_min"]))
            if not 1 <= max_capacity <= 32767 or not 1 <= avg_service_min <= 32767:
                raise ValueError
        except ValueError:
            flash("Capacity and average service time must be whole numbers from 1 to 32767.", "danger")
            return redirect(url_for("queues.manage_queues", business_id=q["business_id"]))

        new_status = request.form.get("status", q["status"])
        if new_status not in ("open", "closed"):
            new_status = q["status"]

        execute(
            "UPDATE queues SET max_capacity = %s, avg_service_min = %s, status = %s WHERE queue_id = %s",
            (max_capacity, avg_service_min, new_status, queue_id),
        )
        flash(f"Queue #{queue_id} updated.", "success")

    return redirect(url_for("queues.manage_queues", business_id=q["business_id"]))


@bp.route("/queues/<int:queue_id>/delete", methods=["POST"])
@roles_required("owner", "admin")
def delete_queue(queue_id):
    """Owner deletes a queue only if it has no entries; otherwise closes it to preserve stats (FR-29)."""
    q = query("SELECT queue_id, business_id FROM queues WHERE queue_id = %s", (queue_id,), one=True)
    if q is None:
        abort(404)
    if not _can_manage_business(q["business_id"]):
        abort(403)

    cnt_row = query("SELECT COUNT(*) AS cnt FROM queue_entries WHERE queue_id = %s", (queue_id,), one=True)
    if cnt_row["cnt"] == 0:
        execute("DELETE FROM queues WHERE queue_id = %s", (queue_id,))
        flash(f"Empty queue #{queue_id} deleted.", "success")
    else:
        execute("UPDATE queues SET status = 'closed' WHERE queue_id = %s", (queue_id,))
        flash(
            f"Queue #{queue_id} has {cnt_row['cnt']} recorded entries, so it was closed instead of deleted to keep statistics accurate.",
            "warning",
        )
    return redirect(url_for("queues.manage_queues", business_id=q["business_id"]))


# ── Employee desk routes (FR-33) ──────────────────────────────────────────────

@bp.route("/queues/<int:queue_id>/desk")
@roles_required("employee", "owner", "admin")
def employee_desk(queue_id):
    """Employee queue desk: call next customer, mark called customer as served or no-show (FR-33)."""
    q = query(
        "SELECT q.queue_id, q.business_id, q.queue_date, q.max_capacity, q.status, q.avg_service_min, "
        "       b.name AS business_name, COALESCE(s.name, 'All services') AS service_name "
        "FROM queues q "
        "JOIN businesses b ON b.business_id = q.business_id "
        "LEFT JOIN services s ON s.service_id = q.service_id "
        "WHERE q.queue_id = %s",
        (queue_id,),
        one=True,
    )
    if q is None:
        abort(404)
    if not _can_serve_business(q["business_id"]):
        abort(403)

    current_employee_id = _get_employee_for_business(q["business_id"])
    can_manage = _can_manage_business(q["business_id"])

    employees = query(
        "SELECT e.employee_id, u.full_name, e.job_title "
        "FROM employees e "
        "JOIN users u ON u.user_id = e.user_id "
        "WHERE e.business_id = %s AND e.is_active = TRUE AND u.is_active = TRUE "
        "ORDER BY u.full_name",
        (q["business_id"],),
    )

    entries = query(
        "SELECT qe.entry_id, qe.ticket_no, qe.status, qe.joined_at, qe.called_at, qe.served_at, "
        "       cu.full_name AS customer_name, cu.phone AS customer_phone, "
        "       eu.full_name AS served_by_name "
        "FROM queue_entries qe "
        "JOIN users cu ON cu.user_id = qe.customer_id "
        "LEFT JOIN employees emp ON emp.employee_id = qe.served_by "
        "LEFT JOIN users eu ON eu.user_id = emp.user_id "
        "WHERE qe.queue_id = %s "
        "ORDER BY qe.ticket_no ASC",
        (queue_id,),
    )

    called_entries = [e for e in entries if e["status"] == "called"]
    waiting_entries = [e for e in entries if e["status"] == "waiting"]
    finished_entries = [e for e in entries if e["status"] in ("served", "no_show", "left")]

    return render_template(
        "queues/desk.html",
        q=q,
        employees=employees,
        current_employee_id=current_employee_id,
        can_manage=can_manage,
        called_entries=called_entries,
        waiting_entries=waiting_entries,
        finished_entries=list(reversed(finished_entries)),
    )


@bp.route("/queues/<int:queue_id>/call-next", methods=["POST"])
@roles_required("employee", "owner", "admin")
def call_next(queue_id):
    """Employee calls the waiting entry with the lowest ticket_no (FR-33)."""
    db = get_db()
    db.rollback()
    cursor = db.cursor(dictionary=True, buffered=True)
    try:
        cursor.execute("SELECT queue_id, business_id FROM queues WHERE queue_id = %s", (queue_id,))
        q = cursor.fetchone()
        if q is None:
            db.rollback()
            abort(404)

        if not _can_serve_business(q["business_id"]):
            db.rollback()
            abort(403)

        if g.user["role"] == "employee":
            employee_id = _get_employee_for_business(q["business_id"])
            if employee_id is None:
                db.rollback()
                abort(403)
        else:
            employee_id_raw = request.form.get("employee_id", "").strip()
            if not employee_id_raw.isdigit():
                db.rollback()
                flash("Please select an active employee.", "danger")
                return redirect(url_for("queues.employee_desk", queue_id=queue_id))
            employee_id = int(employee_id_raw)
            cursor.execute(
                "SELECT e.employee_id FROM employees e "
                "JOIN users u ON u.user_id = e.user_id "
                "WHERE e.employee_id = %s AND e.business_id = %s AND e.is_active = TRUE AND u.is_active = TRUE",
                (employee_id, q["business_id"]),
            )
            if cursor.fetchone() is None:
                db.rollback()
                flash("Selected employee must be an active staff member of this business.", "danger")
                return redirect(url_for("queues.employee_desk", queue_id=queue_id))

        cursor.execute(
            "SELECT entry_id, ticket_no FROM queue_entries "
            "WHERE queue_id = %s AND status = 'waiting' "
            "ORDER BY ticket_no ASC "
            "LIMIT 1 "
            "FOR UPDATE",
            (queue_id,),
        )
        nxt = cursor.fetchone()
        if nxt is None:
            db.rollback()
            flash("No waiting customers left in this queue.", "info")
            return redirect(url_for("queues.employee_desk", queue_id=queue_id))

        cursor.execute(
            "UPDATE queue_entries "
            "SET status = 'called', called_at = NOW(), served_by = %s "
            "WHERE entry_id = %s",
            (employee_id, nxt["entry_id"]),
        )
        db.commit()
        flash(f"Called ticket #{nxt['ticket_no']}.", "success")
    except mysql.connector.Error:
        db.rollback()
        raise
    finally:
        cursor.close()

    return redirect(url_for("queues.employee_desk", queue_id=queue_id))


@bp.route("/queues/entries/<int:entry_id>/status", methods=["POST"])
@roles_required("employee", "owner", "admin")
def mark_entry_status(entry_id):
    """Employee marks a called entry as 'served' or 'no_show' (FR-33)."""
    entry = query(
        "SELECT qe.entry_id, qe.queue_id, qe.ticket_no, qe.status, q.business_id "
        "FROM queue_entries qe "
        "JOIN queues q ON q.queue_id = qe.queue_id "
        "WHERE qe.entry_id = %s",
        (entry_id,),
        one=True,
    )
    if entry is None:
        abort(404)
    if not _can_serve_business(entry["business_id"]):
        abort(403)

    new_status = request.form.get("status", "").strip()
    if new_status not in ("served", "no_show"):
        flash("Invalid target status.", "danger")
        return redirect(url_for("queues.employee_desk", queue_id=entry["queue_id"]))

    if entry["status"] != "called":
        flash("Only currently called tickets can be marked as served or no-show.", "warning")
        return redirect(url_for("queues.employee_desk", queue_id=entry["queue_id"]))

    if new_status == "served":
        execute(
            "UPDATE queue_entries SET status = 'served', served_at = NOW() "
            "WHERE entry_id = %s AND status = 'called'",
            (entry_id,),
        )
        flash(f"Ticket #{entry['ticket_no']} marked as served.", "success")
    else:
        execute(
            "UPDATE queue_entries SET status = 'no_show' "
            "WHERE entry_id = %s AND status = 'called'",
            (entry_id,),
        )
        flash(f"Ticket #{entry['ticket_no']} marked as no-show.", "warning")

    return redirect(url_for("queues.employee_desk", queue_id=entry["queue_id"]))


@bp.route("/businesses/<int:business_id>/queues/stats")
@roles_required("owner", "admin")
def statistics(business_id):
    """Owner queue statistics: average waiting time, served count, and busiest hours using Q-10 (FR-35)."""
    business = _get_business_or_404(business_id)
    if not _can_manage_business(business_id):
        abort(403)

    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()

    date_clauses = ["q.business_id = %s"]
    params = [business_id]
    if start_date:
        try:
            date.fromisoformat(start_date)
            date_clauses.append("q.queue_date >= %s")
            params.append(start_date)
        except ValueError:
            flash("Invalid start date format; filter ignored.", "warning")
            start_date = ""
    if end_date:
        try:
            date.fromisoformat(end_date)
            date_clauses.append("q.queue_date <= %s")
            params.append(end_date)
        except ValueError:
            flash("Invalid end date format; filter ignored.", "warning")
            end_date = ""

    where_sql = " AND ".join(date_clauses)

    # Q-10 part 1: overall summary
    summary = query(
        f"SELECT COUNT(DISTINCT q.queue_id) AS total_queues, "
        f"       COUNT(qe.entry_id) AS total_entries, "
        f"       COALESCE(SUM(qe.status = 'served'), 0) AS served_count, "
        f"       COALESCE(SUM(qe.status = 'no_show'), 0) AS no_show_count, "
        f"       COALESCE(SUM(qe.status = 'left'), 0) AS left_count, "
        f"       ROUND(AVG(CASE WHEN qe.status = 'served' AND qe.called_at IS NOT NULL "
        f"                      THEN TIMESTAMPDIFF(MINUTE, qe.joined_at, qe.called_at) END), 1) AS avg_wait_min, "
        f"       ROUND(AVG(CASE WHEN qe.status = 'served' AND qe.called_at IS NOT NULL AND qe.served_at IS NOT NULL "
        f"                      THEN TIMESTAMPDIFF(MINUTE, qe.called_at, qe.served_at) END), 1) AS avg_service_actual_min "
        f"FROM queues q "
        f"JOIN businesses b ON b.business_id = q.business_id "
        f"JOIN business_owners o ON o.owner_id = b.owner_id "
        f"LEFT JOIN queue_entries qe ON qe.queue_id = q.queue_id "
        f"WHERE {where_sql}",
        tuple(params),
        one=True,
    )

    # Q-10 part 2: busiest hours grouped by HOUR(joined_at)
    busiest_hours = query(
        f"SELECT HOUR(qe.joined_at) AS arrival_hour, "
        f"       COUNT(qe.entry_id) AS total_arrivals, "
        f"       COALESCE(SUM(qe.status = 'served'), 0) AS served_count, "
        f"       ROUND(AVG(CASE WHEN qe.status = 'served' AND qe.called_at IS NOT NULL "
        f"                      THEN TIMESTAMPDIFF(MINUTE, qe.joined_at, qe.called_at) END), 1) AS avg_wait_min "
        f"FROM queues q "
        f"JOIN businesses b ON b.business_id = q.business_id "
        f"JOIN business_owners o ON o.owner_id = b.owner_id "
        f"JOIN queue_entries qe ON qe.queue_id = q.queue_id "
        f"WHERE {where_sql} "
        f"GROUP BY HOUR(qe.joined_at) "
        f"ORDER BY total_arrivals DESC, arrival_hour ASC",
        tuple(params),
    )

    max_arrivals = max((h["total_arrivals"] for h in busiest_hours), default=1)

    daily_rows = query(
        f"SELECT q.queue_id, q.queue_date, COALESCE(s.name, 'All services') AS service_name, q.status, "
        f"       COUNT(qe.entry_id) AS total_entries, "
        f"       COALESCE(SUM(qe.status = 'served'), 0) AS served_count, "
        f"       ROUND(AVG(CASE WHEN qe.status = 'served' AND qe.called_at IS NOT NULL "
        f"                      THEN TIMESTAMPDIFF(MINUTE, qe.joined_at, qe.called_at) END), 1) AS avg_wait_min "
        f"FROM queues q "
        f"LEFT JOIN services s ON s.service_id = q.service_id "
        f"LEFT JOIN queue_entries qe ON qe.queue_id = q.queue_id "
        f"WHERE {where_sql} "
        f"GROUP BY q.queue_id, q.queue_date, s.name, q.status "
        f"ORDER BY q.queue_date DESC, q.queue_id DESC "
        f"LIMIT 30",
        tuple(params),
    )

    return render_template(
        "queues/stats.html",
        b=business,
        summary=summary,
        busiest_hours=busiest_hours,
        max_arrivals=max_arrivals,
        daily_rows=daily_rows,
        start_date=start_date,
        end_date=end_date,
    )
