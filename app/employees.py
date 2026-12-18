"""Employee management, schedules and time-off (FR-15 to FR-21), raw SQL only."""
from contextlib import contextmanager
from datetime import date, time

import mysql.connector
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from app.auth import roles_required
from app.businesses import DAY_NAMES, _can_edit_business
from app.db import execute, get_db, query

bp = Blueprint("employees", __name__)


def _require_managed_business(business_id):
    b = query(
        "SELECT business_id, owner_id, name FROM businesses WHERE business_id = %s AND is_active = TRUE",
        (business_id,), one=True)
    if b is None:
        abort(404)
    if not _can_edit_business(b):
        abort(403)
    return b


def _require_managed_employee(employee_id):
    e = query(
        "SELECT e.employee_id, e.user_id, e.business_id, e.job_title, e.hire_date, e.is_active, "
        "       u.full_name, u.email "
        "FROM employees e JOIN users u ON u.user_id = e.user_id "
        "WHERE e.employee_id = %s",
        (employee_id,), one=True)
    if e is None:
        abort(404)
    return e, _require_managed_business(e["business_id"])


def get_service_employees(service_id):
    """List assigned active employees with their average completed-appointment rating (FR-19)."""
    return query(
        """
        SELECT e.employee_id,
               u.full_name,
               e.job_title,
               e.hire_date,
               e.is_active,
               es.assigned_at,
               ROUND(AVG(r.rating), 2) AS average_rating,
               COUNT(r.review_id) AS review_count
        FROM employees AS e
        JOIN employee_services AS es ON es.employee_id = e.employee_id
        JOIN services AS s ON s.service_id = es.service_id AND s.business_id = e.business_id
        JOIN users AS u ON u.user_id = e.user_id
        LEFT JOIN appointments AS a ON a.employee_id = e.employee_id AND a.status = 'completed'
        LEFT JOIN reviews AS r ON r.appointment_id = a.appointment_id
        WHERE es.service_id = %s AND e.is_active = TRUE AND u.is_active = TRUE
        GROUP BY e.employee_id, u.full_name, e.job_title, e.hire_date, e.is_active, es.assigned_at
        ORDER BY u.full_name, e.employee_id
        """,
        (service_id,),
    )


@contextmanager
def _lock_employee(employee_id):
    """Serialize shift and time-off creation with booking and rescheduling."""
    db = get_db()
    cursor = db.cursor(buffered=True)
    try:
        cursor.execute("SELECT employee_id FROM employees WHERE employee_id = %s FOR UPDATE", (employee_id,))
        if cursor.fetchone() is None:
            abort(404)
        yield cursor
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        cursor.close()


def _form_date(value):
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value and parsed.year >= 1000 else None


def _form_time(value):
    try:
        parsed = time.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is None else None


# ── FR-15: Create employee ─────────────────────────────────────────────────────

@bp.route("/businesses/<int:business_id>/employees/create", methods=["GET", "POST"])
@roles_required("owner", "admin")
def create(business_id):
    business = _require_managed_business(business_id)

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email     = request.form.get("email", "").strip().lower()
        password  = request.form.get("password", "")
        job_title = request.form.get("job_title", "").strip()
        hire_date = _form_date(request.form.get("hire_date", "").strip())
        phone     = request.form.get("phone", "").strip() or None

        errors = []
        if not full_name or len(full_name) > 100:
            errors.append("Full name is required and can be at most 100 characters.")
        if "@" not in email or len(email) > 120:
            errors.append("Enter a valid email of at most 120 characters.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if not job_title or len(job_title) > 60:
            errors.append("Job title is required and can be at most 60 characters.")
        if hire_date is None:
            errors.append("Enter a valid hire date.")
        if phone and len(phone) > 20:
            errors.append("Phone number can be at most 20 characters.")

        if not errors:
            if query("SELECT user_id FROM users WHERE email = %s", (email,), one=True):
                errors.append("An account with this email already exists.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("employees/create.html", b=business, form=request.form)

        pw_hash = generate_password_hash(password)
        db = get_db()
        cur = db.cursor()
        try:
            cur.execute(
                "INSERT INTO users (full_name, email, password_hash, phone, role) "
                "VALUES (%s, %s, %s, %s, 'employee')",
                (full_name, email, pw_hash, phone))
            user_id = cur.lastrowid
            cur.execute(
                "INSERT INTO employees (user_id, business_id, job_title, hire_date) "
                "VALUES (%s, %s, %s, %s)",
                (user_id, business_id, job_title, hire_date))
            db.commit()
        except mysql.connector.IntegrityError as error:
            db.rollback()
            if error.errno != 1062:
                raise
            flash("An account with this email already exists.", "danger")
            return render_template("employees/create.html", b=business, form=request.form)
        except Exception:
            db.rollback()
            raise
        finally:
            cur.close()

        flash(f"Employee '{full_name}' created.", "success")
        return redirect(url_for("employees.manage", business_id=business_id))

    return render_template("employees/create.html", b=business, form={})


# ── FR-15 / FR-16: List employees + edit job title ────────────────────────────

@bp.route("/businesses/<int:business_id>/employees")
@roles_required("owner", "admin")
def manage(business_id):
    business = _require_managed_business(business_id)
    emps = query(
        "SELECT e.employee_id, e.job_title, e.hire_date, e.is_active, "
        "       u.full_name, u.email, u.phone "
        "FROM employees e JOIN users u ON u.user_id = e.user_id "
        "WHERE e.business_id = %s ORDER BY u.full_name",
        (business_id,))
    return render_template("employees/manage.html", b=business, employees=emps)


@bp.route("/employees/<int:employee_id>/edit-title", methods=["POST"])
@roles_required("owner", "admin")
def edit_title(employee_id):
    _, business = _require_managed_employee(employee_id)
    job_title = request.form.get("job_title", "").strip()
    if not job_title or len(job_title) > 60:
        flash("Job title is required and can be at most 60 characters.", "danger")
    else:
        execute("UPDATE employees SET job_title = %s WHERE employee_id = %s",
                (job_title, employee_id))
        flash("Job title updated.", "success")
    return redirect(url_for("employees.manage", business_id=business["business_id"]))


@bp.route("/employees/<int:employee_id>/deactivate", methods=["POST"])
@roles_required("owner", "admin")
def deactivate(employee_id):
    emp, business = _require_managed_employee(employee_id)
    execute("UPDATE employees SET is_active = FALSE WHERE employee_id = %s", (employee_id,))
    flash(f"{emp['full_name']} deactivated.", "warning")
    return redirect(url_for("employees.manage", business_id=business["business_id"]))


# ── FR-17: Weekly schedule ────────────────────────────────────────────────────

@bp.route("/employees/<int:employee_id>/schedule", methods=["GET", "POST"])
@roles_required("owner", "admin")
def schedule(employee_id):
    emp, business = _require_managed_employee(employee_id)

    if request.method == "POST":
        day = request.form.get("day_of_week", type=int)
        start_time = _form_time(request.form.get("start_time", "").strip())
        end_time = _form_time(request.form.get("end_time", "").strip())

        if day is None or not 0 <= day <= 6:
            flash("Select a valid day.", "danger")
        elif start_time is None or end_time is None:
            flash("Enter valid start and end times.", "danger")
        elif start_time >= end_time:
            flash("End time must be after start time.", "danger")
        else:
            with _lock_employee(employee_id) as cursor:
                cursor.execute(
                    "SELECT 1 FROM business_hours WHERE business_id = %s AND day_of_week = %s "
                    "AND is_closed = FALSE AND open_time <= %s AND close_time >= %s FOR UPDATE",
                    (business["business_id"], day, start_time, end_time),
                )
                within_hours = cursor.fetchone() is not None
                cursor.execute(
                    "SELECT 1 FROM employee_schedules WHERE employee_id = %s AND day_of_week = %s "
                    "AND start_time < %s AND end_time > %s LIMIT 1 FOR UPDATE",
                    (employee_id, day, end_time, start_time),
                )
                if not within_hours:
                    flash("The shift must be inside business opening hours.", "danger")
                elif cursor.fetchone():
                    flash("The shift overlaps an existing shift.", "danger")
                else:
                    cursor.execute(
                        "INSERT INTO employee_schedules (employee_id, day_of_week, start_time, end_time) "
                        "VALUES (%s, %s, %s, %s)",
                        (employee_id, day, start_time, end_time),
                    )
                    flash("Shift added.", "success")
                    return redirect(url_for("employees.schedule", employee_id=employee_id))

    schedules = query(
        "SELECT es.schedule_id, es.day_of_week, TIME_FORMAT(es.start_time, '%H:%i') AS start_time, "
        "       TIME_FORMAT(es.end_time, '%H:%i') AS end_time "
        "FROM employee_schedules AS es WHERE es.employee_id = %s ORDER BY es.day_of_week, es.start_time",
        (employee_id,))

    return render_template("employees/schedule.html", emp=emp, b=business,
                           schedules=schedules, day_names=DAY_NAMES, form=request.form)


@bp.route("/employees/schedules/<int:schedule_id>/delete", methods=["POST"])
@roles_required("owner", "admin")
def delete_schedule(schedule_id):
    row = query(
        "SELECT es.schedule_id, es.employee_id, e.business_id "
        "FROM employee_schedules es JOIN employees e ON e.employee_id = es.employee_id "
        "WHERE es.schedule_id = %s",
        (schedule_id,), one=True)
    if row is None:
        abort(404)
    _require_managed_business(row["business_id"])
    execute("DELETE FROM employee_schedules WHERE schedule_id = %s", (schedule_id,))
    flash("Shift removed.", "success")
    return redirect(url_for("employees.schedule", employee_id=row["employee_id"]))


# ── FR-18: Time off ───────────────────────────────────────────────────────────

@bp.route("/employees/<int:employee_id>/time-off", methods=["GET", "POST"])
@roles_required("owner", "admin")
def time_off(employee_id):
    emp, business = _require_managed_employee(employee_id)

    if request.method == "POST":
        start_date = _form_date(request.form.get("start_date", "").strip())
        end_date = _form_date(request.form.get("end_date", "").strip())
        reason     = request.form.get("reason", "vacation").strip()

        if start_date is None or end_date is None:
            flash("Enter valid start and end dates.", "danger")
        elif end_date < start_date:
            flash("End date must be on or after start date.", "danger")
        elif reason not in ("vacation", "sick", "other"):
            flash("Select a valid reason.", "danger")
        else:
            with _lock_employee(employee_id) as cursor:
                cursor.execute(
                    "SELECT 1 FROM employee_time_off "
                    "WHERE employee_id = %s AND start_date <= %s AND end_date >= %s LIMIT 1 FOR UPDATE",
                    (employee_id, end_date, start_date),
                )
                overlap = cursor.fetchone() is not None
                cursor.execute(
                    "SELECT 1 FROM appointments WHERE employee_id = %s AND status = 'confirmed' "
                    "AND appointment_date BETWEEN %s AND %s LIMIT 1 FOR UPDATE",
                    (employee_id, start_date, end_date),
                )
                if overlap:
                    flash("These dates overlap with an existing time-off period.", "danger")
                elif cursor.fetchone():
                    flash("Employee has confirmed appointments in this period.", "danger")
                else:
                    cursor.execute(
                        "INSERT INTO employee_time_off (employee_id, start_date, end_date, reason) "
                        "VALUES (%s, %s, %s, %s)",
                        (employee_id, start_date, end_date, reason),
                    )
                    flash("Time off recorded.", "success")
                    return redirect(url_for("employees.time_off", employee_id=employee_id))

    periods = query(
        "SELECT time_off_id, start_date, end_date, reason, note, created_at "
        "FROM employee_time_off WHERE employee_id = %s ORDER BY start_date DESC",
        (employee_id,))
    return render_template("employees/time_off.html", emp=emp, b=business, periods=periods, form=request.form)


@bp.route("/employees/time-off/<int:time_off_id>/delete", methods=["POST"])
@roles_required("owner", "admin")
def delete_time_off(time_off_id):
    row = query(
        "SELECT t.time_off_id, t.employee_id "
        "FROM employee_time_off t WHERE t.time_off_id = %s",
        (time_off_id,), one=True)
    if row is None:
        abort(404)
    _require_managed_employee(row["employee_id"])
    execute("DELETE FROM employee_time_off WHERE time_off_id = %s", (time_off_id,))
    flash("Time off removed.", "success")
    return redirect(url_for("employees.time_off", employee_id=row["employee_id"]))
