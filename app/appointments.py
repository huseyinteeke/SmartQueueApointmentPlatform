"""Appointments, reviews, and related reports (FR-22 to FR-28; Q-07, Q-08, Q-11). Raw SQL only."""
from datetime import date, datetime, time, timedelta

import mysql.connector
from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from app.auth import login_required, roles_required
from app.db import get_db, query
from app.employees import get_service_employees

bp = Blueprint("appointments", __name__, url_prefix="/appointments")

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
VALID_STATUSES = ("confirmed", "completed", "no_show", "cancelled")
FINAL_STATUSES = ("completed", "no_show", "cancelled")


def _fmt_time(val):
    """Format MySQL TIME (timedelta/time/str) as HH:MM."""
    if val is None:
        return ""
    if isinstance(val, timedelta):
        total_min = int(val.total_seconds()) // 60
        return f"{total_min // 60:02d}:{total_min % 60:02d}"
    if isinstance(val, time):
        return val.strftime("%H:%M")
    return str(val)[:5]


def _parse_time_str(val):
    """Parse 'HH:MM' or 'HH:MM:SS' into datetime.time."""
    parts = val.strip().split(":")
    if len(parts) not in (2, 3):
        raise ValueError("Invalid time format")
    return time(int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) == 3 else 0)


def _execute_rowcount(sql, params=None):
    """Run an UPDATE/DELETE, commit, and return affected row count."""
    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(sql, params)
        db.commit()
        return cur.rowcount
    except mysql.connector.Error:
        db.rollback()
        raise
    finally:
        cur.close()


def _date_arg(name, default=""):
    """Read an optional ISO date from the query string; an invalid date is replaced with the default."""
    value = request.args.get(name)
    if value is None:
        return default
    value = value.strip()
    if not value:
        return ""
    try:
        parsed = date.fromisoformat(value)
        if not 1900 <= parsed.year <= 9000:
            raise ValueError
        return parsed.isoformat()
    except ValueError:
        flash("Invalid date filter ignored. Use YYYY-MM-DD.", "warning")
        return default


def _get_available_slots(employee_id, service_id, target_date_str, exclude_appointment_id=None):
    """Q-07: Generate 15-min available slots using WITH RECURSIVE CTE."""
    sql = """
        WITH RECURSIVE
        shift_windows AS (
            SELECT e.employee_id,
                   s.duration_min,
                   TIMESTAMP(%s, GREATEST(es.start_time, bh.open_time)) AS slot_start_dt,
                   TIMESTAMP(%s, LEAST(es.end_time, bh.close_time))     AS win_end_dt
            FROM employees e
            JOIN users u               ON u.user_id = e.user_id
            JOIN businesses b          ON b.business_id = e.business_id
            JOIN employee_services ev  ON ev.employee_id = e.employee_id
            JOIN services s            ON s.service_id = ev.service_id
                                      AND s.business_id = e.business_id
            JOIN employee_schedules es ON es.employee_id = e.employee_id
                                      AND es.day_of_week = WEEKDAY(%s)
            JOIN business_hours bh     ON bh.business_id = e.business_id
                                      AND bh.day_of_week = WEEKDAY(%s)
            WHERE e.employee_id = %s
              AND s.service_id  = %s
              AND b.is_active   = TRUE
              AND e.is_active   = TRUE
              AND u.is_active   = TRUE
              AND s.is_active   = TRUE
              AND bh.is_closed  = FALSE
              AND GREATEST(es.start_time, bh.open_time) < LEAST(es.end_time, bh.close_time)
        ),
        candidate_slots AS (
            SELECT employee_id,
                   duration_min,
                   slot_start_dt,
                   DATE_ADD(slot_start_dt, INTERVAL duration_min MINUTE) AS slot_end_dt,
                   win_end_dt
            FROM shift_windows
            WHERE DATE_ADD(slot_start_dt, INTERVAL duration_min MINUTE) <= win_end_dt

            UNION ALL

            SELECT employee_id,
                   duration_min,
                   DATE_ADD(slot_start_dt, INTERVAL 15 MINUTE),
                   DATE_ADD(DATE_ADD(slot_start_dt, INTERVAL 15 MINUTE), INTERVAL duration_min MINUTE),
                   win_end_dt
            FROM candidate_slots
            WHERE DATE_ADD(DATE_ADD(slot_start_dt, INTERVAL 15 MINUTE), INTERVAL duration_min MINUTE) <= win_end_dt
        )
        SELECT TIME(cs.slot_start_dt) AS available_start,
               TIME(cs.slot_end_dt)   AS available_end
        FROM candidate_slots cs
        WHERE cs.slot_start_dt > NOW()
          AND NOT EXISTS (
              SELECT 1
              FROM employee_time_off eto
              WHERE eto.employee_id = cs.employee_id
                AND %s BETWEEN eto.start_date AND eto.end_date
          )
          AND NOT EXISTS (
              SELECT 1
              FROM appointments a
              WHERE a.employee_id = cs.employee_id
                AND a.appointment_date = %s
                AND a.status = 'confirmed'
                AND (%s IS NULL OR a.appointment_id <> %s)
                AND a.start_time < TIME(cs.slot_end_dt)
                AND a.end_time   > TIME(cs.slot_start_dt)
          )
        ORDER BY available_start
    """
    params = (
        target_date_str,
        target_date_str,
        target_date_str,
        target_date_str,
        employee_id,
        service_id,
        target_date_str,
        target_date_str,
        exclude_appointment_id,
        exclude_appointment_id,
    )
    rows = query(sql, params)
    return [
        {
            "start": _fmt_time(r["available_start"]),
            "end": _fmt_time(r["available_end"]),
        }
        for r in rows
    ]


def _next_scheduled_date(employee_id):
    """Find the earliest upcoming date matching one of the employee's scheduled weekdays."""
    rows = query(
        "SELECT DISTINCT day_of_week FROM employee_schedules WHERE employee_id = %s ORDER BY day_of_week",
        (employee_id,),
    )
    tomorrow = date.today() + timedelta(days=1)
    if not rows:
        return tomorrow.isoformat()
    work_days = {r["day_of_week"] for r in rows}
    for offset in range(7):
        cand = tomorrow + timedelta(days=offset)
        if cand.weekday() in work_days:
            return cand.isoformat()
    return tomorrow.isoformat()


def _get_employee_schedules(employee_id):
    rows = query(
        """
        SELECT day_of_week, start_time, end_time
        FROM employee_schedules
        WHERE employee_id = %s
        ORDER BY day_of_week, start_time
        """,
        (employee_id,),
    )
    for r in rows:
        r["day_name"] = DAY_NAMES[r["day_of_week"]]
        r["start_str"] = _fmt_time(r["start_time"])
        r["end_str"] = _fmt_time(r["end_time"])
    return rows


def _get_owned_businesses(user_id):
    return query(
        """
        SELECT b.business_id, b.name, b.city, b.is_active, bo.user_id AS owner_user_id
        FROM businesses b
        JOIN business_owners bo ON bo.owner_id = b.owner_id
        WHERE bo.user_id = %s
        ORDER BY b.name
        """,
        (user_id,),
    )


def _get_all_businesses():
    return query(
        """
        SELECT b.business_id, b.name, b.city, b.is_active, bo.user_id AS owner_user_id
        FROM businesses b
        JOIN business_owners bo ON bo.owner_id = b.owner_id
        ORDER BY b.name
        """
    )


# ---------------------------------------------------------------- Customer Appointments (FR-23, FR-26)
@bp.route("/")
@login_required
def index():
    if g.user["role"] in ("owner", "employee", "admin"):
        return redirect(url_for("appointments.business_schedule"))

    customer_id = g.user["user_id"]
    status_filter = request.args.get("status", "").strip()
    business_filter = request.args.get("business_id", type=int)
    date_from = _date_arg("date_from")
    date_to = _date_arg("date_to")

    businesses = query("SELECT business_id, name FROM businesses WHERE is_active = TRUE ORDER BY name")

    sql = """
        SELECT a.appointment_id,
               a.customer_id,
               a.appointment_date,
               a.start_time,
               a.end_time,
               a.booked_price,
               a.status,
               b.business_id,
               b.name          AS business_name,
               s.name          AS service_name,
               u_emp.full_name AS employee_name,
               r.review_id,
               r.rating        AS review_rating
        FROM appointments a
        JOIN services s     ON s.service_id = a.service_id
        JOIN businesses b   ON b.business_id = s.business_id
        JOIN employees e    ON e.employee_id = a.employee_id
        JOIN users u_emp    ON u_emp.user_id = e.user_id
        LEFT JOIN reviews r ON r.appointment_id = a.appointment_id
        WHERE a.customer_id = %s
    """
    params = [customer_id]
    if status_filter in VALID_STATUSES:
        sql += " AND a.status = %s"
        params.append(status_filter)
    if business_filter:
        sql += " AND b.business_id = %s"
        params.append(business_filter)
    if date_from:
        sql += " AND a.appointment_date >= %s"
        params.append(date_from)
    if date_to:
        sql += " AND a.appointment_date <= %s"
        params.append(date_to)
    sql += " ORDER BY a.appointment_date DESC, a.start_time DESC LIMIT 50"

    appointments = query(sql, tuple(params))
    now_plus_2h = datetime.now() + timedelta(hours=2)
    for a in appointments:
        a["start_str"] = _fmt_time(a["start_time"])
        a["end_str"] = _fmt_time(a["end_time"])
        st_time = _parse_time_str(a["start_str"])
        appt_dt = datetime.combine(a["appointment_date"], st_time)
        a["can_modify"] = a["status"] == "confirmed" and appt_dt >= now_plus_2h

    return render_template(
        "appointments/index.html",
        businesses=businesses,
        selected_status=status_filter,
        selected_business_id=business_filter,
        date_from=date_from,
        date_to=date_to,
        appointments=appointments,
    )


# ---------------------------------------------------------------- Q-07 JSON Endpoint (FR-22)
@bp.route("/api/slots")
def api_slots():
    employee_id = request.args.get("employee_id", type=int)
    service_id = request.args.get("service_id", type=int)
    target_date = request.args.get("date", "").strip()
    exclude_id = request.args.get("exclude_appointment_id", type=int)

    if not (employee_id and service_id and target_date):
        return jsonify({"error": "employee_id, service_id, and date (YYYY-MM-DD) are required."}), 400
    try:
        date.fromisoformat(target_date)
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD."}), 400

    slots = _get_available_slots(employee_id, service_id, target_date, exclude_id)
    return jsonify(
        {
            "employee_id": employee_id,
            "service_id": service_id,
            "date": target_date,
            "available_count": len(slots),
            "slots": slots,
        }
    )


# ---------------------------------------------------------------- Book Appointment (FR-22, NFR-10, NFR-11)
@bp.route("/book", methods=["GET", "POST"])
@roles_required("customer")
def book():
    customer_id = g.user["user_id"]

    if request.method == "POST":
        business_id = request.form.get("business_id", type=int)
        service_id = request.form.get("service_id", type=int)
        employee_id = request.form.get("employee_id", type=int)
        appt_date_str = request.form.get("appointment_date", "").strip()
        start_time_str = request.form.get("start_time", "").strip()

        redirect_url = url_for(
            "appointments.book",
            business_id=business_id,
            service_id=service_id,
            employee_id=employee_id,
            date=appt_date_str,
        )

        if not all([service_id, employee_id, appt_date_str, start_time_str]):
            flash("Please select business, service, employee, date, and a time slot.", "danger")
            return redirect(redirect_url)

        try:
            appt_date = date.fromisoformat(appt_date_str)
            start_t = _parse_time_str(start_time_str)
        except ValueError:
            flash("Invalid date or time format.", "danger")
            return redirect(redirect_url)

        start_dt = datetime.combine(appt_date, start_t)
        if start_dt <= datetime.now():
            flash("Appointment date and time must be in the future.", "danger")
            return redirect(redirect_url)

        db = get_db()
        cur = db.cursor(dictionary=True, buffered=True)
        try:
            # 1) Lock employee row to prevent double-booking (NFR-10)
            cur.execute(
                """
                SELECT e.employee_id, e.business_id
                FROM employees e
                JOIN users u      ON u.user_id = e.user_id
                JOIN businesses b ON b.business_id = e.business_id
                WHERE e.employee_id = %s
                  AND e.is_active = TRUE
                  AND u.is_active = TRUE
                  AND b.is_active = TRUE
                FOR UPDATE
                """,
                (employee_id,),
            )
            emp = cur.fetchone()
            if not emp:
                db.rollback()
                flash("Selected employee or business is not active.", "danger")
                return redirect(redirect_url)

            # 2) Verify active customer account
            cur.execute(
                "SELECT user_id FROM users WHERE user_id = %s AND role = 'customer' AND is_active = TRUE",
                (customer_id,),
            )
            if not cur.fetchone():
                db.rollback()
                flash("Customer account is not active.", "danger")
                return redirect(redirect_url)

            # 3) Verify active service and employee-service assignment
            cur.execute(
                """
                SELECT s.service_id, s.duration_min, s.price
                FROM services s
                JOIN employee_services ev ON ev.service_id = s.service_id
                WHERE s.service_id = %s
                  AND ev.employee_id = %s
                  AND s.business_id = %s
                  AND s.is_active = TRUE
                """,
                (service_id, employee_id, emp["business_id"]),
            )
            svc = cur.fetchone()
            if not svc:
                db.rollback()
                flash("This employee does not perform the selected active service.", "danger")
                return redirect(redirect_url)

            end_dt = start_dt + timedelta(minutes=svc["duration_min"])
            if end_dt.date() != appt_date or end_dt.time() <= start_t:
                db.rollback()
                flash("Appointment must start and end on the same day.", "danger")
                return redirect(redirect_url)
            end_t = end_dt.time()

            # 4) Verify business opening hours
            cur.execute(
                """
                SELECT 1
                FROM business_hours
                WHERE business_id = %s
                  AND day_of_week = WEEKDAY(%s)
                  AND is_closed = FALSE
                  AND open_time <= %s
                  AND close_time >= %s
                """,
                (emp["business_id"], appt_date_str, start_t, end_t),
            )
            if not cur.fetchone():
                db.rollback()
                flash("Selected time falls outside business opening hours.", "danger")
                return redirect(redirect_url)

            # 5) Read the current shift after locking the employee.
            cur.execute(
                """
                SELECT 1
                FROM employee_schedules
                WHERE employee_id = %s
                  AND day_of_week = WEEKDAY(%s)
                  AND start_time <= %s
                  AND end_time >= %s
                FOR SHARE
                """,
                (employee_id, appt_date_str, start_t, end_t),
            )
            if not cur.fetchone():
                db.rollback()
                flash("Selected time is outside the employee's weekly shift.", "danger")
                return redirect(redirect_url)

            # 6) Verify employee has no time off on that date
            cur.execute(
                """
                SELECT 1
                FROM employee_time_off
                WHERE employee_id = %s AND %s BETWEEN start_date AND end_date
                """,
                (employee_id, appt_date_str),
            )
            if cur.fetchone():
                db.rollback()
                flash("Employee is on time off on the selected date.", "danger")
                return redirect(redirect_url)

            # 7) Verify no overlapping confirmed appointment
            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM appointments
                WHERE employee_id = %s
                  AND appointment_date = %s
                  AND status = 'confirmed'
                  AND start_time < %s
                  AND end_time > %s
                """,
                (employee_id, appt_date_str, end_t, start_t),
            )
            if cur.fetchone()["cnt"] > 0:
                db.rollback()
                flash("That time slot was just booked. Please pick another slot.", "warning")
                return redirect(redirect_url)

            # 8) Insert with booked_price snapshot copied from services
            cur.execute(
                """
                INSERT INTO appointments (
                    customer_id, employee_id, service_id,
                    appointment_date, start_time, end_time,
                    booked_price, status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'confirmed')
                """,
                (customer_id, employee_id, service_id, appt_date_str, start_t, end_t, svc["price"]),
            )
            new_id = cur.lastrowid
            db.commit()
            flash(f"Appointment #{new_id} booked successfully for {appt_date_str} at {_fmt_time(start_t)}.", "success")
            return redirect(url_for("appointments.index"))
        except mysql.connector.Error as err:
            db.rollback()
            flash(f"Database error while booking: {err.msg}", "danger")
            return redirect(redirect_url)
        finally:
            cur.close()

    # GET: progressive selection (Business -> Service -> Employee -> Date -> Q-07 slots)
    businesses = query("SELECT business_id, name, city FROM businesses WHERE is_active = TRUE ORDER BY name")
    valid_biz_ids = {b["business_id"] for b in businesses}

    business_id = request.args.get("business_id", type=int)
    if business_id not in valid_biz_ids:
        if business_id is not None:
            flash("Selected business is not active.", "warning")
        business_id = businesses[0]["business_id"] if businesses else None

    service_id = request.args.get("service_id", type=int)
    employee_id = request.args.get("employee_id", type=int)
    target_date = request.args.get("date", "").strip()

    services = []
    if business_id:
        services = query(
            """
            SELECT service_id, name, duration_min, price
            FROM services
            WHERE business_id = %s AND is_active = TRUE
            ORDER BY name
            """,
            (business_id,),
        )
        valid_service_ids = {s["service_id"] for s in services}
        if service_id not in valid_service_ids:
            service_id = services[0]["service_id"] if services else None

    employees = []
    if service_id:
        employees = get_service_employees(service_id)
        valid_emp_ids = {e["employee_id"] for e in employees}
        if employee_id not in valid_emp_ids:
            employee_id = employees[0]["employee_id"] if employees else None

    schedules = []
    slots = []
    if employee_id:
        schedules = _get_employee_schedules(employee_id)
        if not target_date:
            target_date = _next_scheduled_date(employee_id)
        if service_id and target_date:
            try:
                date.fromisoformat(target_date)
                slots = _get_available_slots(employee_id, service_id, target_date)
            except ValueError:
                flash("Invalid date format.", "danger")

    return render_template(
        "appointments/book.html",
        businesses=businesses,
        services=services,
        employees=employees,
        schedules=schedules,
        slots=slots,
        business_id=business_id,
        service_id=service_id,
        employee_id=employee_id,
        target_date=target_date,
        min_date=date.today().isoformat(),
    )


# ---------------------------------------------------------------- Reschedule Appointment (FR-23, NFR-10)
@bp.route("/<int:appointment_id>/reschedule", methods=["GET", "POST"])
@roles_required("customer")
def reschedule(appointment_id):
    appt = query(
        """
        SELECT a.appointment_id, a.customer_id, a.employee_id, a.service_id,
               a.appointment_date, a.start_time, a.end_time, a.booked_price, a.status,
               s.name AS service_name, s.duration_min, s.business_id,
               b.name AS business_name, u_emp.full_name AS employee_name
        FROM appointments a
        JOIN services s   ON s.service_id = a.service_id
        JOIN businesses b ON b.business_id = s.business_id
        JOIN employees e  ON e.employee_id = a.employee_id
        JOIN users u_emp  ON u_emp.user_id = e.user_id
        WHERE a.appointment_id = %s
        """,
        (appointment_id,),
        one=True,
    )
    if not appt:
        abort(404)
    if appt["customer_id"] != g.user["user_id"]:
        abort(403)

    appt["start_str"] = _fmt_time(appt["start_time"])
    appt["end_str"] = _fmt_time(appt["end_time"])

    if request.method == "POST":
        new_date_str = request.form.get("appointment_date", "").strip()
        new_start_str = request.form.get("start_time", "").strip()
        back_url = url_for("appointments.reschedule", appointment_id=appointment_id, date=new_date_str)

        try:
            new_date = date.fromisoformat(new_date_str)
            new_start_t = _parse_time_str(new_start_str)
        except ValueError:
            flash("Invalid date or time.", "danger")
            return redirect(back_url)

        new_start_dt = datetime.combine(new_date, new_start_t)
        if new_start_dt <= datetime.now():
            flash("New appointment time must be in the future.", "danger")
            return redirect(back_url)

        new_end_dt = new_start_dt + timedelta(minutes=appt["duration_min"])
        if new_end_dt.date() != new_date or new_end_dt.time() <= new_start_t:
            flash("Appointment must start and end on the same day.", "danger")
            return redirect(back_url)
        new_end_t = new_end_dt.time()

        db = get_db()
        cur = db.cursor(dictionary=True, buffered=True)
        try:
            # Lock employee row (NFR-10)
            cur.execute(
                """
                SELECT e.employee_id
                FROM employees e
                JOIN users u      ON u.user_id = e.user_id
                JOIN businesses b ON b.business_id = e.business_id
                WHERE e.employee_id = %s
                  AND e.is_active = TRUE
                  AND u.is_active = TRUE
                  AND b.is_active = TRUE
                FOR UPDATE
                """,
                (appt["employee_id"],),
            )
            if not cur.fetchone():
                db.rollback()
                flash("Assigned employee or business is no longer active.", "danger")
                return redirect(back_url)

            # Enforce ownership + 2-hour rule on original appointment (FR-23)
            cur.execute(
                """
                SELECT 1
                FROM appointments
                WHERE appointment_id = %s
                  AND customer_id = %s
                  AND status = 'confirmed'
                  AND TIMESTAMP(appointment_date, start_time) >= DATE_ADD(NOW(), INTERVAL 2 HOUR)
                """,
                (appointment_id, g.user["user_id"]),
            )
            if not cur.fetchone():
                db.rollback()
                flash("Only confirmed appointments starting at least 2 hours from now can be rescheduled.", "danger")
                return redirect(url_for("appointments.index"))

            # Check business hours, employee shift, time off, and overlap (excluding self)
            cur.execute(
                """
                SELECT 1 FROM business_hours
                WHERE business_id = %s AND day_of_week = WEEKDAY(%s)
                  AND is_closed = FALSE AND open_time <= %s AND close_time >= %s
                """,
                (appt["business_id"], new_date_str, new_start_t, new_end_t),
            )
            if not cur.fetchone():
                db.rollback()
                flash("Selected time is outside business opening hours.", "danger")
                return redirect(back_url)

            cur.execute(
                """
                SELECT 1 FROM employee_schedules
                WHERE employee_id = %s AND day_of_week = WEEKDAY(%s)
                  AND start_time <= %s AND end_time >= %s
                FOR SHARE
                """,
                (appt["employee_id"], new_date_str, new_start_t, new_end_t),
            )
            if not cur.fetchone():
                db.rollback()
                flash("Selected time is outside the employee's working shift.", "danger")
                return redirect(back_url)

            cur.execute(
                "SELECT 1 FROM employee_time_off WHERE employee_id = %s AND %s BETWEEN start_date AND end_date",
                (appt["employee_id"], new_date_str),
            )
            if cur.fetchone():
                db.rollback()
                flash("Employee is on time off on the selected date.", "danger")
                return redirect(back_url)

            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM appointments
                WHERE employee_id = %s
                  AND appointment_date = %s
                  AND status = 'confirmed'
                  AND appointment_id <> %s
                  AND start_time < %s
                  AND end_time > %s
                """,
                (appt["employee_id"], new_date_str, appointment_id, new_end_t, new_start_t),
            )
            if cur.fetchone()["cnt"] > 0:
                db.rollback()
                flash("Selected slot conflicts with another confirmed appointment.", "warning")
                return redirect(back_url)

            cur.execute(
                """
                UPDATE appointments
                SET appointment_date = %s, start_time = %s, end_time = %s
                WHERE appointment_id = %s AND customer_id = %s
                """,
                (new_date_str, new_start_t, new_end_t, appointment_id, g.user["user_id"]),
            )
            db.commit()
            flash(f"Appointment #{appointment_id} rescheduled to {new_date_str} at {_fmt_time(new_start_t)}.", "success")
            return redirect(url_for("appointments.index"))
        except mysql.connector.Error as err:
            db.rollback()
            flash(f"Database error: {err.msg}", "danger")
            return redirect(back_url)
        finally:
            cur.close()

    appt_dt = datetime.combine(appt["appointment_date"], _parse_time_str(appt["start_str"]))
    if appt["status"] != "confirmed" or appt_dt < datetime.now() + timedelta(hours=2):
        flash("Only confirmed appointments starting at least 2 hours from now can be rescheduled.", "warning")
        return redirect(url_for("appointments.index"))

    target_date = request.args.get("date", "").strip() or _next_scheduled_date(appt["employee_id"])
    schedules = _get_employee_schedules(appt["employee_id"])
    slots = []
    try:
        date.fromisoformat(target_date)
        slots = _get_available_slots(
            appt["employee_id"], appt["service_id"], target_date, exclude_appointment_id=appointment_id
        )
    except ValueError:
        flash("Invalid date format.", "danger")

    return render_template(
        "appointments/reschedule.html",
        appt=appt,
        schedules=schedules,
        slots=slots,
        target_date=target_date,
        min_date=date.today().isoformat(),
    )


# ---------------------------------------------------------------- Cancel Appointment (FR-23, NFR-12)
@bp.route("/<int:appointment_id>/cancel", methods=["POST"])
@roles_required("customer")
def cancel(appointment_id):
    appt = query(
        "SELECT appointment_id, customer_id FROM appointments WHERE appointment_id = %s",
        (appointment_id,),
        one=True,
    )
    if not appt:
        abort(404)
    if appt["customer_id"] != g.user["user_id"]:
        abort(403)

    try:
        affected = _execute_rowcount(
            """
            UPDATE appointments
            SET status = 'cancelled'
            WHERE appointment_id = %s
              AND customer_id = %s
              AND status = 'confirmed'
              AND TIMESTAMP(appointment_date, start_time) >= DATE_ADD(NOW(), INTERVAL 2 HOUR)
            """,
            (appointment_id, g.user["user_id"]),
        )
    except mysql.connector.Error as err:
        flash(f"Database error while cancelling: {err.msg}", "danger")
        return redirect(url_for("appointments.index"))

    if affected:
        flash(f"Appointment #{appointment_id} was cancelled (record preserved for history).", "success")
    else:
        flash("Could not cancel: appointment must be confirmed and start at least 2 hours away.", "warning")
    return redirect(url_for("appointments.index"))


# ---------------------------------------------------------------- Business / Employee Schedule & Status Update (FR-20, FR-24, FR-25)
@bp.route("/schedule")
@roles_required("owner", "employee", "admin")
def business_schedule():
    role = g.user["role"]
    req_business_id = request.args.get("business_id", type=int)
    req_employee_id = request.args.get("employee_id", type=int)
    service_id = request.args.get("service_id", type=int)
    status_filter = request.args.get("status", "").strip()
    today = date.today().isoformat()
    view = "week" if request.args.get("view") == "week" else "day"
    date_filter = _date_arg("date", today if role == "employee" else "")
    if view == "week" and not date_filter:
        date_filter = today

    # Daily list: one date. Weekly list: Monday to Sunday of the week that contains the date (FR-25).
    range_start = range_end = prev_date = next_date = None
    if date_filter:
        selected = date.fromisoformat(date_filter)
        range_start = range_end = selected
        if view == "week":
            range_start = selected - timedelta(days=selected.weekday())
            range_end = range_start + timedelta(days=6)
        step = timedelta(days=7 if view == "week" else 1)
        prev_date = (selected - step).isoformat()
        next_date = (selected + step).isoformat()

    businesses = []
    selected_business = None
    employee_id = req_employee_id
    weekly_shifts = []

    if role == "employee":
        emp = query(
            """
            SELECT e.employee_id, e.business_id, e.is_active,
                   b.name, b.city, b.is_active AS business_is_active,
                   bo.user_id AS owner_user_id
            FROM employees e
            JOIN businesses b       ON b.business_id = e.business_id
            JOIN business_owners bo ON bo.owner_id = b.owner_id
            WHERE e.user_id = %s
            """,
            (g.user["user_id"],),
            one=True,
        )
        if not emp or not emp["is_active"]:
            abort(403)
        if req_business_id and req_business_id != emp["business_id"]:
            abort(403)
        if req_employee_id and req_employee_id != emp["employee_id"]:
            abort(403)
        selected_business = {
            "business_id": emp["business_id"],
            "name": emp["name"],
            "city": emp["city"],
            "is_active": emp["business_is_active"],
            "owner_user_id": emp["owner_user_id"],
        }
        businesses = [selected_business]
        employee_id = emp["employee_id"]
        weekly_shifts = _get_employee_schedules(employee_id)
    elif role == "owner":
        businesses = _get_owned_businesses(g.user["user_id"])
        owned_ids = {b["business_id"] for b in businesses}
        if req_business_id is not None:
            if req_business_id not in owned_ids:
                abort(403)
            business_id = req_business_id
        else:
            business_id = businesses[0]["business_id"] if businesses else None
        selected_business = next((b for b in businesses if b["business_id"] == business_id), None)
    else:  # admin
        businesses = _get_all_businesses()
        business_id = req_business_id or (businesses[0]["business_id"] if businesses else None)
        selected_business = next((b for b in businesses if b["business_id"] == business_id), None)
        if req_business_id is not None and selected_business is None:
            abort(404)

    employees, services, appointments = [], [], []
    if selected_business:
        biz_id = selected_business["business_id"]
        employees = query(
            """
            SELECT e.employee_id, u.full_name
            FROM employees e JOIN users u ON u.user_id = e.user_id
            WHERE e.business_id = %s ORDER BY u.full_name
            """,
            (biz_id,),
        )
        services = query(
            "SELECT service_id, name FROM services WHERE business_id = %s ORDER BY name",
            (biz_id,),
        )
        sql = """
            SELECT a.appointment_id, a.appointment_date, a.start_time, a.end_time,
                   a.booked_price, a.status,
                   u_cust.full_name AS customer_name,
                   u_emp.full_name  AS employee_name,
                   s.name           AS service_name
            FROM appointments a
            JOIN users u_cust       ON u_cust.user_id = a.customer_id
            JOIN employees e        ON e.employee_id = a.employee_id
            JOIN users u_emp        ON u_emp.user_id = e.user_id
            JOIN services s         ON s.service_id = a.service_id
            JOIN businesses b       ON b.business_id = s.business_id
            JOIN business_owners bo ON bo.owner_id = b.owner_id
            WHERE b.business_id = %s
        """
        params = [biz_id]
        if role == "owner":
            sql += " AND bo.user_id = %s"
            params.append(g.user["user_id"])
        if employee_id:
            sql += " AND a.employee_id = %s"
            params.append(employee_id)
        if service_id:
            sql += " AND a.service_id = %s"
            params.append(service_id)
        if status_filter in VALID_STATUSES:
            sql += " AND a.status = %s"
            params.append(status_filter)
        if date_filter:
            sql += (" AND a.appointment_date BETWEEN %s AND %s "
                    "ORDER BY a.appointment_date, a.start_time, a.appointment_id")
            params += [range_start, range_end]
        else:
            sql += " ORDER BY a.appointment_date DESC, a.start_time DESC LIMIT 60"

        appointments = query(sql, tuple(params))
        for a in appointments:
            a["start_str"] = _fmt_time(a["start_time"])
            a["end_str"] = _fmt_time(a["end_time"])

    return render_template(
        "appointments/schedule.html",
        businesses=businesses,
        selected_business=selected_business,
        employees=employees,
        services=services,
        appointments=appointments,
        selected_employee_id=employee_id,
        selected_service_id=service_id,
        selected_status=status_filter,
        selected_date=date_filter,
        view=view,
        range_start=range_start,
        range_end=range_end,
        prev_date=prev_date,
        next_date=next_date,
        day_names=DAY_NAMES,
        today=today,
        weekly_shifts=weekly_shifts,
        statuses=VALID_STATUSES,
        final_statuses=FINAL_STATUSES,
        is_employee=(role == "employee"),
    )


@bp.route("/<int:appointment_id>/status", methods=["POST"])
@roles_required("owner", "employee", "admin")
def update_status(appointment_id):
    new_status = request.form.get("status", "").strip()

    appt = query(
        """
        SELECT a.appointment_id, a.employee_id, a.status,
               s.business_id, bo.user_id AS owner_user_id
        FROM appointments a
        JOIN services s         ON s.service_id = a.service_id
        JOIN businesses b       ON b.business_id = s.business_id
        JOIN business_owners bo ON bo.owner_id = b.owner_id
        WHERE a.appointment_id = %s
        """,
        (appointment_id,),
        one=True,
    )
    if not appt:
        abort(404)

    role = g.user["role"]
    if role == "owner" and appt["owner_user_id"] != g.user["user_id"]:
        abort(403)
    if role == "employee":
        emp = query(
            "SELECT employee_id FROM employees WHERE user_id = %s AND is_active = TRUE",
            (g.user["user_id"],),
            one=True,
        )
        if not emp or emp["employee_id"] != appt["employee_id"]:
            abort(403)

    redirect_kwargs = {} if role == "employee" else {"business_id": appt["business_id"]}
    for field in ("date", "view"):
        if "return_" + field in request.form:
            redirect_kwargs[field] = request.form["return_" + field]

    # Only allow transitioning confirmed appointments to a terminal status
    # (prevents double-booking via re-confirming and preserves review integrity)
    if new_status not in FINAL_STATUSES:
        flash("Only transitions from 'confirmed' to 'completed', 'no_show', or 'cancelled' are allowed.", "danger")
        return redirect(url_for("appointments.business_schedule", **redirect_kwargs))

    try:
        affected = _execute_rowcount(
            """
            UPDATE appointments
            SET status = %s
            WHERE appointment_id = %s
              AND status = 'confirmed'
            """,
            (new_status, appointment_id),
        )
    except mysql.connector.Error as err:
        flash(f"Database error while updating status: {err.msg}", "danger")
        return redirect(url_for("appointments.business_schedule", **redirect_kwargs))

    if affected:
        flash(f"Appointment #{appointment_id} status updated to '{new_status}'.", "success")
    else:
        flash("Only 'confirmed' appointments can be updated.", "warning")
    return redirect(url_for("appointments.business_schedule", **redirect_kwargs))


# ---------------------------------------------------------------- Reviews CRUD & Owner Reply (FR-27, FR-28)
@bp.route("/reviews")
def list_reviews():
    businesses = query(
        """
        SELECT b.business_id, b.name, b.city, bo.user_id AS owner_user_id
        FROM businesses b
        JOIN business_owners bo ON bo.owner_id = b.owner_id
        WHERE b.is_active = TRUE
        ORDER BY b.name
        """
    )
    req_biz_id = request.args.get("business_id", type=int)
    if req_biz_id is not None:
        selected_business = next((b for b in businesses if b["business_id"] == req_biz_id), None)
        if selected_business is None:
            abort(404)
    elif g.user and g.user["role"] == "owner":
        selected_business = next((b for b in businesses if b["owner_user_id"] == g.user["user_id"]), None)
        if selected_business is None and businesses:
            selected_business = businesses[0]
    else:
        selected_business = businesses[0] if businesses else None

    can_reply = bool(
        g.user
        and selected_business
        and (
            g.user["role"] == "admin"
            or (g.user["role"] == "owner" and selected_business["owner_user_id"] == g.user["user_id"])
        )
    )

    summary = None
    reviews = []
    if selected_business:
        biz_id = selected_business["business_id"]
        summary = query(
            """
            SELECT COUNT(r.review_id) AS review_count,
                   ROUND(AVG(r.rating), 2) AS avg_rating
            FROM reviews r
            JOIN appointments a ON a.appointment_id = r.appointment_id
            JOIN services s     ON s.service_id = a.service_id
            WHERE s.business_id = %s
            """,
            (biz_id,),
            one=True,
        )
        reviews = query(
            """
            SELECT r.review_id, r.appointment_id, r.rating, r.comment,
                   r.owner_reply, r.replied_at, r.created_at,
                   s.name AS service_name,
                   u_cust.full_name AS customer_name,
                   a.customer_id
            FROM reviews r
            JOIN appointments a ON a.appointment_id = r.appointment_id
            JOIN services s     ON s.service_id = a.service_id
            JOIN users u_cust   ON u_cust.user_id = a.customer_id
            WHERE s.business_id = %s
            ORDER BY r.created_at DESC
            LIMIT 40
            """,
            (biz_id,),
        )

    return render_template(
        "appointments/reviews.html",
        businesses=businesses,
        selected_business=selected_business,
        summary=summary,
        reviews=reviews,
        can_reply=can_reply,
    )


@bp.route("/<int:appointment_id>/review", methods=["GET", "POST"])
@roles_required("customer")
def create_review(appointment_id):
    appt = query(
        """
        SELECT a.appointment_id, a.customer_id, a.appointment_date, a.status,
               b.name AS business_name, s.name AS service_name, u_emp.full_name AS employee_name
        FROM appointments a
        JOIN services s   ON s.service_id = a.service_id
        JOIN businesses b ON b.business_id = s.business_id
        JOIN employees e  ON e.employee_id = a.employee_id
        JOIN users u_emp  ON u_emp.user_id = e.user_id
        WHERE a.appointment_id = %s
        """,
        (appointment_id,),
        one=True,
    )
    if not appt:
        abort(404)
    if appt["customer_id"] != g.user["user_id"]:
        abort(403)

    if appt["status"] != "completed":
        flash("Reviews can only be written for completed appointments.", "warning")
        return redirect(url_for("appointments.index"))

    existing = query(
        "SELECT review_id FROM reviews WHERE appointment_id = %s",
        (appointment_id,),
        one=True,
    )
    if existing and request.method == "GET":
        flash("You already reviewed this appointment. You can edit your review below.", "info")
        return redirect(url_for("appointments.edit_review", review_id=existing["review_id"]))

    if request.method == "POST":
        rating = request.form.get("rating", type=int)
        comment = request.form.get("comment", "").strip() or None

        if rating is None or not (1 <= rating <= 5):
            flash("Rating must be between 1 and 5.", "danger")
            return render_template("appointments/review_form.html", appt=appt, review=None)

        try:
            db = get_db()
            cur = db.cursor()
            try:
                cur.execute(
                    """
                    INSERT INTO reviews (appointment_id, rating, comment)
                    SELECT a.appointment_id, %s, %s
                    FROM appointments a
                    WHERE a.appointment_id = %s
                      AND a.customer_id = %s
                      AND a.status = 'completed'
                    """,
                    (rating, comment, appointment_id, g.user["user_id"]),
                )
                inserted = cur.rowcount
                db.commit()
            except mysql.connector.Error:
                db.rollback()
                raise
            finally:
                cur.close()

            if inserted:
                flash("Review submitted successfully.", "success")
            else:
                flash("Review could not be submitted: appointment is no longer eligible.", "warning")
            return redirect(url_for("appointments.index"))
        except mysql.connector.IntegrityError:
            flash("A review already exists for this appointment.", "warning")
            return redirect(url_for("appointments.index"))
        except mysql.connector.Error as err:
            flash(f"Database error while saving review: {err.msg}", "danger")
            return redirect(url_for("appointments.index"))

    return render_template("appointments/review_form.html", appt=appt, review=None)


@bp.route("/reviews/<int:review_id>/edit", methods=["GET", "POST"])
@roles_required("customer")
def edit_review(review_id):
    review = query(
        """
        SELECT r.review_id, r.appointment_id, r.rating, r.comment,
               a.customer_id, a.appointment_date,
               b.name AS business_name, s.name AS service_name, u_emp.full_name AS employee_name
        FROM reviews r
        JOIN appointments a ON a.appointment_id = r.appointment_id
        JOIN services s     ON s.service_id = a.service_id
        JOIN businesses b   ON b.business_id = s.business_id
        JOIN employees e    ON e.employee_id = a.employee_id
        JOIN users u_emp    ON u_emp.user_id = e.user_id
        WHERE r.review_id = %s
        """,
        (review_id,),
        one=True,
    )
    if not review:
        abort(404)
    if review["customer_id"] != g.user["user_id"]:
        abort(403)

    if request.method == "POST":
        rating = request.form.get("rating", type=int)
        comment = request.form.get("comment", "").strip() or None
        if rating is None or not (1 <= rating <= 5):
            flash("Rating must be between 1 and 5.", "danger")
            return render_template("appointments/review_form.html", appt=review, review=review)

        try:
            _execute_rowcount(
                """
                UPDATE reviews r
                JOIN appointments a ON a.appointment_id = r.appointment_id
                SET r.rating = %s, r.comment = %s
                WHERE r.review_id = %s AND a.customer_id = %s
                """,
                (rating, comment, review_id, g.user["user_id"]),
            )
            flash("Review updated.", "success")
        except mysql.connector.Error as err:
            flash(f"Database error while updating review: {err.msg}", "danger")
        return redirect(url_for("appointments.index"))

    return render_template("appointments/review_form.html", appt=review, review=review)


@bp.route("/reviews/<int:review_id>/delete", methods=["POST"])
@roles_required("customer", "admin")
def delete_review(review_id):
    rev = query(
        """
        SELECT r.review_id, a.customer_id, s.business_id
        FROM reviews r
        JOIN appointments a ON a.appointment_id = r.appointment_id
        JOIN services s     ON s.service_id = a.service_id
        WHERE r.review_id = %s
        """,
        (review_id,),
        one=True,
    )
    if not rev:
        abort(404)
    if g.user["role"] == "customer" and rev["customer_id"] != g.user["user_id"]:
        abort(403)

    try:
        affected = _execute_rowcount(
            """
            DELETE r
            FROM reviews r
            JOIN appointments a ON a.appointment_id = r.appointment_id
            WHERE r.review_id = %s AND a.customer_id = %s
            """,
            (review_id, rev["customer_id"]),
        )
    except mysql.connector.Error as err:
        flash(f"Database error while deleting review: {err.msg}", "danger")
        return redirect(url_for("appointments.index"))

    if affected:
        flash("Review deleted.", "success")
    else:
        flash("Review not found or cannot be deleted.", "warning")

    if g.user["role"] == "admin":
        return redirect(url_for("appointments.list_reviews", business_id=rev["business_id"]))
    return redirect(url_for("appointments.index"))


@bp.route("/reviews/<int:review_id>/reply", methods=["POST"])
@roles_required("owner", "admin")
def reply_review(review_id):
    rev = query(
        """
        SELECT r.review_id, s.business_id, bo.user_id AS owner_user_id
        FROM reviews r
        JOIN appointments a     ON a.appointment_id = r.appointment_id
        JOIN services s         ON s.service_id = a.service_id
        JOIN businesses b       ON b.business_id = s.business_id
        JOIN business_owners bo ON bo.owner_id = b.owner_id
        WHERE r.review_id = %s
        """,
        (review_id,),
        one=True,
    )
    if not rev:
        abort(404)
    if g.user["role"] == "owner" and rev["owner_user_id"] != g.user["user_id"]:
        abort(403)

    action = request.form.get("action", "save")
    reply_text = request.form.get("owner_reply", "").strip()
    target_owner_user_id = g.user["user_id"] if g.user["role"] == "owner" else rev["owner_user_id"]

    try:
        if action == "remove" or not reply_text:
            affected = _execute_rowcount(
                """
                UPDATE reviews r
                JOIN appointments a     ON a.appointment_id = r.appointment_id
                JOIN services s         ON s.service_id = a.service_id
                JOIN businesses b       ON b.business_id = s.business_id
                JOIN business_owners bo ON bo.owner_id = b.owner_id
                SET r.owner_reply = NULL, r.replied_at = NULL
                WHERE r.review_id = %s AND b.business_id = %s AND bo.user_id = %s
                """,
                (review_id, rev["business_id"], target_owner_user_id),
            )
            msg = "Owner reply removed." if affected else "No reply removed."
        else:
            affected = _execute_rowcount(
                """
                UPDATE reviews r
                JOIN appointments a     ON a.appointment_id = r.appointment_id
                JOIN services s         ON s.service_id = a.service_id
                JOIN businesses b       ON b.business_id = s.business_id
                JOIN business_owners bo ON bo.owner_id = b.owner_id
                SET r.owner_reply = %s, r.replied_at = NOW()
                WHERE r.review_id = %s AND b.business_id = %s AND bo.user_id = %s
                """,
                (reply_text, review_id, rev["business_id"], target_owner_user_id),
            )
            msg = "Owner reply saved." if affected else "Authorization check failed."
    except mysql.connector.Error as err:
        flash(f"Database error while updating reply: {err.msg}", "danger")
        return redirect(url_for("appointments.list_reviews", business_id=rev["business_id"]))

    flash(msg, "success" if affected else "warning")
    return redirect(url_for("appointments.list_reviews", business_id=rev["business_id"]))


# ---------------------------------------------------------------- Complex Reports: Q-08 & Q-11
@bp.route("/reports")
@roles_required("owner", "admin")
def reports():
    role = g.user["role"]
    req_biz_id = request.args.get("business_id", type=int)

    if role == "owner":
        businesses = _get_owned_businesses(g.user["user_id"])
        owned_ids = {b["business_id"] for b in businesses}
        if req_biz_id is not None:
            if req_biz_id not in owned_ids:
                abort(403)
            business_id = req_biz_id
        else:
            business_id = businesses[0]["business_id"] if businesses else None
    else:  # admin
        businesses = _get_all_businesses()
        if req_biz_id is not None:
            business_id = req_biz_id
            if not any(b["business_id"] == business_id for b in businesses):
                abort(404)
        else:
            default_biz = query(
                """
                SELECT s.business_id
                FROM appointments a
                JOIN services s ON s.service_id = a.service_id
                WHERE a.status IN ('cancelled', 'no_show')
                  AND a.appointment_date >= DATE_SUB(CURDATE(), INTERVAL 3 MONTH)
                GROUP BY s.business_id, a.customer_id
                HAVING COUNT(*) >= 3
                ORDER BY COUNT(*) DESC
                LIMIT 1
                """,
                one=True,
            )
            business_id = default_biz["business_id"] if default_biz else (businesses[0]["business_id"] if businesses else None)

    selected_business = next((b for b in businesses if b["business_id"] == business_id), None)

    frequent_cancellations = []
    reply_stats = []
    if selected_business:
        biz_id = selected_business["business_id"]
        # Q-08: Customers with >= 3 cancellations or no-shows in the last 3 months
        frequent_cancellations = query(
            """
            SELECT u.user_id,
                   u.full_name,
                   u.email,
                   COUNT(*) AS total_missed_or_cancelled,
                   SUM(CASE WHEN a.status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_count,
                   SUM(CASE WHEN a.status = 'no_show'   THEN 1 ELSE 0 END) AS no_show_count
            FROM appointments a
            JOIN users u    ON u.user_id = a.customer_id
            JOIN services s ON s.service_id = a.service_id
            WHERE s.business_id = %s
              AND a.status IN ('cancelled', 'no_show')
              AND a.appointment_date >= DATE_SUB(CURDATE(), INTERVAL 3 MONTH)
            GROUP BY u.user_id, u.full_name, u.email
            HAVING COUNT(*) >= 3
            ORDER BY total_missed_or_cancelled DESC, u.full_name
            """,
            (biz_id,),
        )

        # Q-11: Owner reply rate and average reply time per service
        reply_stats = query(
            """
            SELECT s.service_id,
                   s.name AS service_name,
                   COUNT(r.review_id) AS total_reviews,
                   SUM(CASE WHEN r.owner_reply IS NOT NULL THEN 1 ELSE 0 END) AS replied_reviews,
                   ROUND(
                       SUM(CASE WHEN r.owner_reply IS NOT NULL THEN 1 ELSE 0 END) * 100.0 / COUNT(r.review_id),
                       2
                   ) AS reply_rate_pct,
                   ROUND(
                       AVG(TIMESTAMPDIFF(HOUR, r.created_at, r.replied_at)),
                       2
                   ) AS avg_reply_hours
            FROM reviews r
            JOIN appointments a     ON a.appointment_id = r.appointment_id
            JOIN services s         ON s.service_id = a.service_id
            JOIN businesses b       ON b.business_id = s.business_id
            JOIN business_owners bo ON bo.owner_id = b.owner_id
            WHERE b.business_id = %s
              AND bo.user_id = %s
            GROUP BY s.service_id, s.name
            ORDER BY reply_rate_pct ASC, total_reviews DESC
            """,
            (biz_id, selected_business["owner_user_id"]),
        )

    return render_template(
        "appointments/reports.html",
        businesses=businesses,
        selected_business=selected_business,
        frequent_cancellations=frequent_cancellations,
        reply_stats=reply_stats,
    )