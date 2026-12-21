"""Business search, business page, CRUD and top-rated query (FR-04 to FR-07), raw SQL only."""
from datetime import time

import mysql.connector
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from app.auth import login_required, roles_required
from app.db import execute, get_db, like_pattern, query

bp = Blueprint("businesses", __name__, url_prefix="/businesses")

_TOP_RATED_SQL = """
SELECT b.business_id,
       b.name,
       b.city,
       ROUND(AVG(r.rating), 2) AS avg_rating,
       COUNT(r.review_id)      AS review_count
FROM businesses b
JOIN services s     ON s.business_id = b.business_id
JOIN appointments a ON a.service_id  = s.service_id
JOIN reviews r      ON r.appointment_id = a.appointment_id
WHERE b.is_active = TRUE
  AND b.city     = %s
  AND b.category = %s
GROUP BY b.business_id, b.name, b.city
HAVING COUNT(r.review_id) >= 5
ORDER BY avg_rating DESC, review_count DESC
"""

CATEGORY_LABELS = {
    "hair_salon": "Hair salon",
    "barber": "Barber",
    "beauty_center": "Beauty center",
    "repair_shop": "Repair shop",
    "service_center": "Service center",
    "other": "Other",
}
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _can_edit_business(business):
    """Return True if g.user may edit/delete this business row."""
    if g.user is None:
        return False
    if g.user["role"] == "admin":
        return True
    if g.user["role"] == "owner":
        owner = query(
            "SELECT owner_id FROM business_owners WHERE user_id = %s",
            (g.user["user_id"],), one=True)
        return owner is not None and owner["owner_id"] == business["owner_id"]
    return False


# ── Public routes ─────────────────────────────────────────────────────────────

@bp.route("/")
def search():
    city = request.args.get("city", "")
    category = request.args.get("category", "")
    name = request.args.get("name", "").strip()

    sql = ("SELECT business_id, name, category, city, address, phone "
           "FROM businesses WHERE is_active = TRUE")
    params = []
    if name:
        sql += " AND name LIKE %s"
        params.append(like_pattern(name))
    if city:
        sql += " AND city = %s"
        params.append(city)
    if category:
        sql += " AND category = %s"
        params.append(category)
    sql += " ORDER BY city, name"

    rows = query(sql, params)
    cities = [r["city"] for r in query("SELECT DISTINCT city FROM businesses WHERE is_active = TRUE ORDER BY city")]
    return render_template("businesses/search.html", businesses=rows, cities=cities,
                           categories=CATEGORY_LABELS, city=city, category=category, name=name)


@bp.route("/mine")
@roles_required("owner")
def mine():
    """Home page of an owner: all own businesses, including inactive ones (FR-02, FR-04)."""
    rows = query(
        "SELECT b.business_id, b.name, b.category, b.city, b.is_active, "
        "       (SELECT COUNT(*) FROM services s "
        "        WHERE s.business_id = b.business_id AND s.is_active = TRUE) AS services, "
        "       (SELECT COUNT(*) FROM employees e "
        "        WHERE e.business_id = b.business_id AND e.is_active = TRUE) AS employees, "
        "       (SELECT COUNT(*) FROM appointments a JOIN services s ON s.service_id = a.service_id "
        "        WHERE s.business_id = b.business_id AND a.status = 'confirmed' "
        "          AND a.appointment_date = CURRENT_DATE) AS today_appointments "
        "FROM businesses b JOIN business_owners o ON o.owner_id = b.owner_id "
        "WHERE o.user_id = %s ORDER BY b.is_active DESC, b.name",
        (g.user["user_id"],))
    return render_template("businesses/mine.html", businesses=rows, categories=CATEGORY_LABELS)


@bp.route("/<int:business_id>")
def detail(business_id):
    business = query(
        "SELECT b.business_id, b.name, b.category, b.city, b.address, b.phone, b.description, "
        "       b.owner_id, b.is_active, u.full_name AS owner_name "
        "FROM businesses b "
        "JOIN business_owners o ON o.owner_id = b.owner_id "
        "JOIN users u ON u.user_id = o.user_id "
        "WHERE b.business_id = %s",
        (business_id,), one=True)
    # an inactive business is visible only to its owner and the admin
    if business is None or (not business["is_active"] and not _can_edit_business(business)):
        abort(404)
    rating = query(
        "SELECT ROUND(AVG(r.rating), 2) AS avg_rating, COUNT(r.review_id) AS review_count "
        "FROM reviews r "
        "JOIN appointments a ON a.appointment_id = r.appointment_id "
        "JOIN services s     ON s.service_id = a.service_id "
        "WHERE s.business_id = %s",
        (business_id,), one=True)
    services = query(
        "SELECT service_id, name, duration_min, price FROM services "
        "WHERE business_id = %s AND is_active = TRUE ORDER BY name",
        (business_id,))
    hours = query(
        "SELECT day_of_week, open_time, close_time, is_closed "
        "FROM business_hours WHERE business_id = %s ORDER BY day_of_week",
        (business_id,))
    hhmm = lambda td: f"{td.seconds // 3600:02d}:{td.seconds % 3600 // 60:02d}"
    for h in hours:
        h["text"] = "Closed" if h["is_closed"] else f"{hhmm(h['open_time'])} to {hhmm(h['close_time'])}"
    can_edit = _can_edit_business(business)
    return render_template("businesses/detail.html", b=business, hours=hours,
                           categories=CATEGORY_LABELS, day_names=DAY_NAMES,
                           can_edit=can_edit, rating=rating, services=services)


@bp.route("/top-rated")
def top_rated():
    """Q-01: top-rated businesses filtered by city and category (FR-06)."""
    city     = request.args.get("city", "")
    category = request.args.get("category", "")

    results = []
    if city and category:
        results = query(_TOP_RATED_SQL, (city, category))

    cities = [r["city"] for r in query(
        "SELECT DISTINCT city FROM businesses WHERE is_active = TRUE ORDER BY city")]
    return render_template("businesses/top_rated.html",
                           results=results, cities=cities,
                           categories=CATEGORY_LABELS,
                           city=city, category=category)


# ── FR-04: Create business (owner or admin) ───────────────────────────────────

def _validate_business_form():
    """Read the business fields from the form and return (values, errors)."""
    values = {
        "name":        request.form.get("name", "").strip(),
        "category":    request.form.get("category", "").strip(),
        "city":        request.form.get("city", "").strip(),
        "address":     request.form.get("address", "").strip(),
        "phone":       request.form.get("phone", "").strip() or None,
        "description": request.form.get("description", "").strip() or None,
    }
    errors = []
    for field, label, limit in (("name", "Business name", 120), ("city", "City", 60), ("address", "Address", 255)):
        if not values[field] or len(values[field]) > limit:
            errors.append(f"{label} is required and can be at most {limit} characters.")
    if values["category"] not in CATEGORY_LABELS:
        errors.append("Invalid category.")
    if values["phone"] and len(values["phone"]) > 20:
        errors.append("Phone number can be at most 20 characters.")
    if values["description"] and len(values["description"]) > 5000:
        errors.append("Description can be at most 5000 characters.")
    return values, errors


def _new_business_owner_id():
    """Owners create businesses for themselves; the admin selects an active owner."""
    if g.user["role"] == "owner":
        row = query("SELECT owner_id FROM business_owners WHERE user_id = %s", (g.user["user_id"],), one=True)
    else:
        row = query(
            "SELECT o.owner_id FROM business_owners o JOIN users u ON u.user_id = o.user_id "
            "WHERE o.owner_id = %s AND u.is_active = TRUE AND u.role = 'owner'",
            (request.form.get("owner_id", type=int),), one=True)
    return row["owner_id"] if row else None


@bp.route("/create", methods=["GET", "POST"])
@roles_required("owner", "admin")
def create():
    if request.method == "POST":
        values, errors = _validate_business_form()
        owner_id = _new_business_owner_id()
        if owner_id is None:
            errors.append("Select an active owner.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("businesses/create.html", form=request.form,
                                   categories=CATEGORY_LABELS, owners=_get_owner_choices())

        db = get_db()
        cur = db.cursor()
        try:
            cur.execute(
                "INSERT INTO businesses (owner_id, name, category, city, address, phone, description) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (owner_id, values["name"], values["category"], values["city"],
                 values["address"], values["phone"], values["description"]))
            business_id = cur.lastrowid
            for day in range(7):
                if day == 6:
                    cur.execute(
                        "INSERT INTO business_hours (business_id, day_of_week, is_closed) VALUES (%s, %s, TRUE)",
                        (business_id, day))
                else:
                    cur.execute(
                        "INSERT INTO business_hours (business_id, day_of_week, open_time, close_time, is_closed) "
                        "VALUES (%s, %s, '09:00:00', '18:00:00', FALSE)",
                        (business_id, day))
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            cur.close()

        flash(f"Business '{values['name']}' created.", "success")
        return redirect(url_for("businesses.detail", business_id=business_id))

    owners = _get_owner_choices()
    return render_template("businesses/create.html", form={},
                           categories=CATEGORY_LABELS, owners=owners)


def _get_owner_choices():
    """Return owner rows for the dropdown of the admin; an owner needs no choice."""
    if g.user["role"] != "admin":
        return []
    return query(
        "SELECT o.owner_id, u.full_name FROM business_owners o "
        "JOIN users u ON u.user_id = o.user_id "
        "WHERE u.is_active = TRUE AND u.role = 'owner' ORDER BY u.full_name")


def _parse_time(value):
    try:
        parsed = time.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is None else None


def _save_hours(business_id):
    """Save the opening hours of one day (FR-05). Returns an error message or None.

    Shifts and upcoming confirmed appointments must stay inside the new hours.
    """
    day = request.form.get("day_of_week", type=int)
    is_closed = request.form.get("is_closed") == "1"
    open_time = close_time = None

    if day is None or not 0 <= day <= 6:
        return "Invalid day."
    if not is_closed:
        open_time = _parse_time(request.form.get("open_time", "").strip())
        close_time = _parse_time(request.form.get("close_time", "").strip())
        if open_time is None or close_time is None:
            return "Enter valid opening and closing times."
        if close_time <= open_time:
            return "Closing time must be later than opening time."

    db = get_db()
    cur = db.cursor(buffered=True)
    try:
        # Lock the employees first, as booking and shift changes do, so nothing is added while we check
        cur.execute("SELECT employee_id FROM employees WHERE business_id = %s ORDER BY employee_id FOR UPDATE",
                    (business_id,))
        cur.execute(
            "SELECT COUNT(*) FROM appointments a JOIN employees e ON e.employee_id = a.employee_id "
            "WHERE e.business_id = %s AND a.status = 'confirmed' AND a.appointment_date >= CURRENT_DATE "
            "AND TIMESTAMP(a.appointment_date, a.end_time) > CURRENT_TIMESTAMP "
            "AND WEEKDAY(a.appointment_date) = %s AND (%s OR a.start_time < %s OR a.end_time > %s) FOR SHARE",
            (business_id, day, is_closed, open_time, close_time))
        booked = cur.fetchone()[0]
        cur.execute(
            "SELECT COUNT(*) FROM employee_schedules es JOIN employees e ON e.employee_id = es.employee_id "
            "WHERE e.business_id = %s AND es.day_of_week = %s "
            "AND (%s OR es.start_time < %s OR es.end_time > %s) FOR SHARE",
            (business_id, day, is_closed, open_time, close_time))
        shifts = cur.fetchone()[0]
        if booked or shifts:
            db.rollback()
            return (f"{DAY_NAMES[day]} was not changed: {booked} upcoming confirmed appointment(s) and "
                    f"{shifts} employee shift(s) would be outside the new hours. Change them first.")
        cur.execute(
            "UPDATE business_hours SET open_time = %s, close_time = %s, is_closed = %s "
            "WHERE business_id = %s AND day_of_week = %s",
            (open_time, close_time, is_closed, business_id, day))
        db.commit()
    except mysql.connector.Error:
        db.rollback()
        raise
    finally:
        cur.close()
    return None


# ── FR-04 / FR-05: Edit business details and hours ────────────────────────────

@bp.route("/<int:business_id>/edit", methods=["GET", "POST"])
@login_required
def edit(business_id):
    business = query(
        "SELECT business_id, owner_id, name, category, city, address, phone, description "
        "FROM businesses WHERE business_id = %s AND is_active = TRUE",
        (business_id,), one=True)
    if business is None:
        abort(404)
    if not _can_edit_business(business):
        abort(403)

    hours = query(
        "SELECT day_of_week, open_time, close_time, is_closed "
        "FROM business_hours WHERE business_id = %s ORDER BY day_of_week",
        (business_id,))

    if request.method == "POST":
        action = request.form.get("action", "details")

        if action == "details":
            values, errors = _validate_business_form()
            if not errors:
                execute(
                    "UPDATE businesses SET name=%s, category=%s, city=%s, address=%s, phone=%s, description=%s "
                    "WHERE business_id = %s",
                    (values["name"], values["category"], values["city"], values["address"],
                     values["phone"], values["description"], business_id))
                flash("Business details updated.", "success")
                return redirect(url_for("businesses.detail", business_id=business_id))
            for e in errors:
                flash(e, "danger")
            business.update(values)

        elif action == "hours":
            error = _save_hours(business_id)
            if error:
                flash(error, "danger")
            else:
                flash("Opening hours updated.", "success")
            return redirect(url_for("businesses.edit", business_id=business_id))

    hhmm = lambda td: f"{td.seconds // 3600:02d}:{td.seconds % 3600 // 60:02d}" if td else ""
    return render_template("businesses/edit.html", b=business, hours=hours,
                           categories=CATEGORY_LABELS, day_names=DAY_NAMES, hhmm=hhmm)


# ── FR-04 / FR-07: Delete or deactivate business ─────────────────────────────

@bp.route("/<int:business_id>/delete", methods=["POST"])
@login_required
def delete(business_id):
    business = query(
        "SELECT business_id, owner_id FROM businesses WHERE business_id = %s",
        (business_id,), one=True)
    if business is None:
        abort(404)
    if not _can_edit_business(business):
        abort(403)

    has_history = query(
        "SELECT EXISTS ( "
        "  SELECT 1 FROM appointments a JOIN services s ON s.service_id = a.service_id "
        "  WHERE s.business_id = %s "
        ") OR EXISTS ( "
        "  SELECT 1 FROM queues q WHERE q.business_id = %s "
        ") AS has_history",
        (business_id, business_id), one=True)["has_history"]

    if has_history:
        execute("UPDATE businesses SET is_active = FALSE WHERE business_id = %s", (business_id,))
        flash("Business has appointment/queue history — it was deactivated instead of deleted.", "warning")
    else:
        db = get_db()
        cur = db.cursor()
        try:
            # employees are removed with the business (ON DELETE CASCADE), so their login accounts are closed
            cur.execute(
                "UPDATE users u JOIN employees e ON e.user_id = u.user_id "
                "SET u.is_active = FALSE WHERE e.business_id = %s AND u.role = 'employee'",
                (business_id,))
            cur.execute("DELETE FROM businesses WHERE business_id = %s", (business_id,))
            db.commit()
        except mysql.connector.Error:
            db.rollback()
            raise
        finally:
            cur.close()
        flash("Business deleted.", "success")
    return redirect(url_for("businesses.mine" if g.user["role"] == "owner" else "admin.businesses"))
