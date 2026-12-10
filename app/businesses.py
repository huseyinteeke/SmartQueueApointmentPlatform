"""Business search, business page, CRUD and top-rated query (FR-04 to FR-07), raw SQL only."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from app.auth import login_required, roles_required
from app.db import execute, get_db, query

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
HAVING COUNT(r.review_id) >= 0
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

    sql = ("SELECT business_id, name, category, city, address, phone "
           "FROM businesses WHERE is_active = TRUE")
    params = []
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
                           categories=CATEGORY_LABELS, city=city, category=category)


@bp.route("/<int:business_id>")
def detail(business_id):
    business = query(
        "SELECT b.business_id, b.name, b.category, b.city, b.address, b.phone, b.description, "
        "       b.owner_id, u.full_name AS owner_name "
        "FROM businesses b "
        "JOIN business_owners o ON o.owner_id = b.owner_id "
        "JOIN users u ON u.user_id = o.user_id "
        "WHERE b.business_id = %s AND b.is_active = TRUE",
        (business_id,), one=True)
    if business is None:
        abort(404)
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
                           can_edit=can_edit)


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

@bp.route("/create", methods=["GET", "POST"])
@roles_required("owner", "admin")
def create():
    if request.method == "POST":
        name        = request.form.get("name", "").strip()
        category    = request.form.get("category", "").strip()
        city        = request.form.get("city", "").strip()
        address     = request.form.get("address", "").strip()
        phone       = request.form.get("phone", "").strip() or None
        description = request.form.get("description", "").strip() or None
        owner_id_raw = request.form.get("owner_id", "").strip()

        errors = []
        if not name:    errors.append("Business name is required.")
        if category not in CATEGORY_LABELS: errors.append("Invalid category.")
        if not city:    errors.append("City is required.")
        if not address: errors.append("Address is required.")
        if not owner_id_raw.isdigit(): errors.append("Owner is required.")

        if errors:
            for e in errors:
                flash(e, "danger")
            owners = _get_owner_choices()
            return render_template("businesses/create.html", form=request.form,
                                   categories=CATEGORY_LABELS, owners=owners)

        owner_id = int(owner_id_raw)
        db = get_db()
        cur = db.cursor()
        try:
            cur.execute(
                "INSERT INTO businesses (owner_id, name, category, city, address, phone, description) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (owner_id, name, category, city, address, phone, description))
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

        flash(f"Business '{name}' created.", "success")
        return redirect(url_for("businesses.detail", business_id=business_id))

    owners = _get_owner_choices()
    return render_template("businesses/create.html", form={},
                           categories=CATEGORY_LABELS, owners=owners)


def _get_owner_choices():
    """Return owner rows for the create/edit dropdowns."""
    return query(
        "SELECT o.owner_id, u.full_name FROM business_owners o "
        "JOIN users u ON u.user_id = o.user_id WHERE u.is_active = TRUE ORDER BY u.full_name")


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
            name        = request.form.get("name", "").strip()
            category    = request.form.get("category", "").strip()
            city        = request.form.get("city", "").strip()
            address     = request.form.get("address", "").strip()
            phone       = request.form.get("phone", "").strip() or None
            description = request.form.get("description", "").strip() or None

            if not name or not city or not address or category not in CATEGORY_LABELS:
                flash("Name, category, city and address are required.", "danger")
            else:
                execute(
                    "UPDATE businesses SET name=%s, category=%s, city=%s, address=%s, phone=%s, description=%s "
                    "WHERE business_id = %s",
                    (name, category, city, address, phone, description, business_id))
                flash("Business details updated.", "success")
                return redirect(url_for("businesses.detail", business_id=business_id))

        elif action == "hours":
            day_raw      = request.form.get("day_of_week", "").strip()
            is_closed    = request.form.get("is_closed") == "1"
            open_time    = request.form.get("open_time", "").strip() or None
            close_time   = request.form.get("close_time", "").strip() or None

            if not day_raw.isdigit() or not (0 <= int(day_raw) <= 6):
                flash("Invalid day.", "danger")
            elif not is_closed and (not open_time or not close_time):
                flash("Open time and close time are required when the business is open.", "danger")
            elif not is_closed and close_time <= open_time:
                flash("Closing time must be later than opening time.", "danger")
            else:
                execute(
                    "UPDATE business_hours SET open_time=%s, close_time=%s, is_closed=%s "
                    "WHERE business_id=%s AND day_of_week=%s",
                    (None if is_closed else open_time,
                     None if is_closed else close_time,
                     is_closed, business_id, int(day_raw)))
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
        execute("DELETE FROM businesses WHERE business_id = %s", (business_id,))
        flash("Business deleted.", "success")
    return redirect(url_for("businesses.search"))
