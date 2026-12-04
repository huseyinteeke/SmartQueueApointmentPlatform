"""Employee management, schedules and time-off (FR-15 to FR-21), raw SQL only."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from app.db import execute, get_db, query

bp = Blueprint("employees", __name__)

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _get_business_or_404(business_id):
    b = query(
        "SELECT business_id, name FROM businesses WHERE business_id = %s AND is_active = TRUE",
        (business_id,), one=True)
    if b is None:
        abort(404)
    return b


def _get_employee_or_404(employee_id):
    e = query(
        "SELECT e.employee_id, e.user_id, e.business_id, e.job_title, e.hire_date, e.is_active, "
        "       u.full_name, u.email "
        "FROM employees e JOIN users u ON u.user_id = e.user_id "
        "WHERE e.employee_id = %s",
        (employee_id,), one=True)
    if e is None:
        abort(404)
    return e


# ── FR-15: Create employee ─────────────────────────────────────────────────────

@bp.route("/businesses/<int:business_id>/employees/create", methods=["GET", "POST"])
def create(business_id):
    business = _get_business_or_404(business_id)

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email     = request.form.get("email", "").strip().lower()
        password  = request.form.get("password", "")
        job_title = request.form.get("job_title", "").strip()
        hire_date = request.form.get("hire_date", "").strip()
        phone     = request.form.get("phone", "").strip() or None

        errors = []
        if not full_name: errors.append("Full name is required.")
        if not email or "@" not in email: errors.append("Valid email is required.")
        if len(password) < 6: errors.append("Password must be at least 6 characters.")
        if not job_title: errors.append("Job title is required.")
        if not hire_date: errors.append("Hire date is required.")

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
            employee_id = cur.lastrowid
            db.commit()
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
def manage(business_id):
    business = _get_business_or_404(business_id)
    emps = query(
        "SELECT e.employee_id, e.job_title, e.hire_date, e.is_active, "
        "       u.full_name, u.email, u.phone "
        "FROM employees e JOIN users u ON u.user_id = e.user_id "
        "WHERE e.business_id = %s ORDER BY u.full_name",
        (business_id,))
    return render_template("employees/manage.html", b=business, employees=emps)


@bp.route("/employees/<int:employee_id>/edit-title", methods=["POST"])
def edit_title(employee_id):
    emp = _get_employee_or_404(employee_id)
    job_title = request.form.get("job_title", "").strip()
    if not job_title:
        flash("Job title cannot be empty.", "danger")
    else:
        execute("UPDATE employees SET job_title = %s WHERE employee_id = %s",
                (job_title, employee_id))
        flash("Job title updated.", "success")
    return redirect(url_for("employees.manage", business_id=emp["business_id"]))


@bp.route("/employees/<int:employee_id>/deactivate", methods=["POST"])
def deactivate(employee_id):
    emp = _get_employee_or_404(employee_id)
    execute("UPDATE employees SET is_active = FALSE WHERE employee_id = %s", (employee_id,))
    flash(f"{emp['full_name']} deactivated.", "warning")
    return redirect(url_for("employees.manage", business_id=emp["business_id"]))


# ── FR-17: Weekly schedule ────────────────────────────────────────────────────

@bp.route("/employees/<int:employee_id>/schedule", methods=["GET", "POST"])
def schedule(employee_id):
    emp = _get_employee_or_404(employee_id)
    business = _get_business_or_404(emp["business_id"])

    if request.method == "POST":
        day_raw    = request.form.get("day_of_week", "").strip()
        start_time = request.form.get("start_time", "").strip()
        end_time   = request.form.get("end_time", "").strip()

        errors = []
        if not day_raw.isdigit() or not (0 <= int(day_raw) <= 6):
            errors.append("Invalid day.")
        if not start_time or not end_time:
            errors.append("Start and end time are required.")
        elif start_time >= end_time:
            errors.append("End time must be after start time.")

        if not errors:
            day = int(day_raw)
            # Check the business is open that day
            bh = query(
                "SELECT is_closed, open_time, close_time FROM business_hours "
                "WHERE business_id = %s AND day_of_week = %s",
                (emp["business_id"], day), one=True)
            if bh and bh["is_closed"]:
                errors.append("The business is closed on that day.")

        if not errors:
            execute(
                "INSERT INTO employee_schedules (employee_id, day_of_week, start_time, end_time) "
                "VALUES (%s, %s, %s, %s)",
                (employee_id, int(day_raw), start_time, end_time))
            flash("Shift added.", "success")
            return redirect(url_for("employees.schedule", employee_id=employee_id))

        for e in errors:
            flash(e, "danger")

    schedules = query(
        "SELECT schedule_id, day_of_week, start_time, end_time "
        "FROM employee_schedules WHERE employee_id = %s ORDER BY day_of_week, start_time",
        (employee_id,))

    hhmm = lambda td: f"{td.seconds // 3600:02d}:{td.seconds % 3600 // 60:02d}" if td else ""
    return render_template("employees/schedule.html", emp=emp, b=business,
                           schedules=schedules, day_names=DAY_NAMES, hhmm=hhmm)


@bp.route("/employees/schedules/<int:schedule_id>/delete", methods=["POST"])
def delete_schedule(schedule_id):
    row = query(
        "SELECT es.schedule_id, es.employee_id, e.business_id "
        "FROM employee_schedules es JOIN employees e ON e.employee_id = es.employee_id "
        "WHERE es.schedule_id = %s",
        (schedule_id,), one=True)
    if row is None:
        abort(404)
    execute("DELETE FROM employee_schedules WHERE schedule_id = %s", (schedule_id,))
    flash("Shift removed.", "success")
    return redirect(url_for("employees.schedule", employee_id=row["employee_id"]))


# ── FR-18: Time off ───────────────────────────────────────────────────────────

@bp.route("/employees/<int:employee_id>/time-off", methods=["GET", "POST"])
def time_off(employee_id):
    emp = _get_employee_or_404(employee_id)
    business = _get_business_or_404(emp["business_id"])

    if request.method == "POST":
        start_date = request.form.get("start_date", "").strip()
        end_date   = request.form.get("end_date", "").strip()
        reason     = request.form.get("reason", "vacation").strip()

        errors = []
        if not start_date or not end_date:
            errors.append("Start and end dates are required.")
        elif end_date < start_date:
            errors.append("End date must be on or after start date.")
        if reason not in ("vacation", "sick", "other"):
            errors.append("Invalid reason.")

        if not errors:
            # Check for overlap
            overlap = query(
                "SELECT time_off_id FROM employee_time_off "
                "WHERE employee_id = %s AND start_date <= %s AND end_date >= %s",
                (employee_id, end_date, start_date), one=True)
            if overlap:
                errors.append("These dates overlap with an existing time-off period.")

        if not errors:
            # Check no confirmed appointments in this range
            conflict = query(
                "SELECT appointment_id FROM appointments "
                "WHERE employee_id = %s AND status = 'confirmed' "
                "AND appointment_date BETWEEN %s AND %s",
                (employee_id, start_date, end_date), one=True)
            if conflict:
                errors.append("Employee has confirmed appointments in this period.")

        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            execute(
                "INSERT INTO employee_time_off (employee_id, start_date, end_date, reason) "
                "VALUES (%s, %s, %s, %s)",
                (employee_id, start_date, end_date, reason))
            flash("Time off recorded.", "success")
            return redirect(url_for("employees.time_off", employee_id=employee_id))

    periods = query(
        "SELECT time_off_id, start_date, end_date, reason, note, created_at "
        "FROM employee_time_off WHERE employee_id = %s ORDER BY start_date DESC",
        (employee_id,))
    return render_template("employees/time_off.html", emp=emp, b=business, periods=periods)


@bp.route("/employees/time-off/<int:time_off_id>/delete", methods=["POST"])
def delete_time_off(time_off_id):
    row = query(
        "SELECT t.time_off_id, t.employee_id "
        "FROM employee_time_off t WHERE t.time_off_id = %s",
        (time_off_id,), one=True)
    if row is None:
        abort(404)
    execute("DELETE FROM employee_time_off WHERE time_off_id = %s", (time_off_id,))
    flash("Time off removed.", "success")
    return redirect(url_for("employees.time_off", employee_id=row["employee_id"]))
