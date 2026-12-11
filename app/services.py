"""Service catalog, categories, employee-service matching and service reports (FR-08 to FR-14). """
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

import mysql.connector
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from app.auth import roles_required
from app.db import execute, query

bp = Blueprint("services", __name__)

SORT_OPTIONS = {
    "name_asc":      ("s.name ASC", "Name (A-Z)"),
    "price_asc":     ("s.price ASC, s.name ASC", "Price (Low to High)"),
    "price_desc":    ("s.price DESC, s.name ASC", "Price (High to Low)"),
    "duration_asc":  ("s.duration_min ASC, s.name ASC", "Duration (Shortest first)"),
    "duration_desc": ("s.duration_min DESC, s.name ASC", "Duration (Longest first)"),
}

# Q-03: Bookings and revenue per service in a date range (FR-14)
_Q03_REVENUE_SQL = """
SELECT s.service_id,
       s.name                              AS service_name,
       sc.name                             AS category_name,
       s.price                             AS current_price,
       s.is_active,
       COUNT(a.appointment_id)             AS completed_bookings,
       COALESCE(SUM(a.booked_price), 0.00) AS total_revenue
FROM services s
LEFT JOIN service_categories sc ON sc.category_id = s.category_id
LEFT JOIN appointments a        ON a.service_id = s.service_id
                               AND a.status = 'completed'
                               AND a.appointment_date BETWEEN %s AND %s
WHERE s.business_id = %s
GROUP BY s.service_id, s.name, sc.name, s.price, s.is_active
ORDER BY total_revenue DESC, completed_bookings DESC, s.name ASC
"""

# Q-04: Active services not booked in the last 30 days (FR-10, FR-14)
_Q04_UNBOOKED_SQL = """
SELECT s.service_id,
       s.name         AS service_name,
       sc.name        AS category_name,
       s.duration_min,
       s.price,
       (
           SELECT MAX(a2.appointment_date)
           FROM appointments a2
           WHERE a2.service_id = s.service_id
             AND a2.status <> 'cancelled'
       )              AS last_booked_date
FROM services s
LEFT JOIN service_categories sc ON sc.category_id = s.category_id
WHERE s.business_id = %s
  AND s.is_active = TRUE
  AND NOT EXISTS (
      SELECT 1
      FROM appointments a
      WHERE a.service_id = s.service_id
        AND a.appointment_date >= CURRENT_DATE - INTERVAL 30 DAY
        AND a.status <> 'cancelled'
  )
ORDER BY last_booked_date ASC, s.name ASC
"""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_business_or_404(business_id):
    business = query(
        "SELECT business_id, owner_id, name, is_active "
        "FROM businesses "
        "WHERE business_id = %s",
        (business_id,),
        one=True,
    )
    if business is None:
        abort(404)
    return business


def _can_manage_business(business):
    """Return True if g.user is an admin or the owner of this business."""
    if g.user is None:
        return False
    if g.user["role"] == "admin":
        return True
    if g.user["role"] == "owner":
        owner = query(
            "SELECT owner_id FROM business_owners WHERE user_id = %s",
            (g.user["user_id"],),
            one=True,
        )
        return owner is not None and owner["owner_id"] == business["owner_id"]
    return False


def _require_manage_business(business_id):
    business = _get_business_or_404(business_id)
    if not _can_manage_business(business):
        abort(403)
    return business


def _safe_next_url(fallback):
    nxt = (request.form.get("next") or request.args.get("next") or "").strip()
    if nxt.startswith("/") and not nxt.startswith("//"):
        return nxt
    return fallback


def _validate_service_form(business_id, form, exclude_service_id=None):
    """Validate FR-08 service form fields and return (cleaned_data, errors)."""
    errors = []
    name = (form.get("name") or "").strip()
    description = (form.get("description") or "").strip() or None
    raw_cat = (form.get("category_id") or "").strip()
    raw_dur = (form.get("duration_min") or "").strip()
    raw_price = (form.get("price") or "").strip()

    if not name:
        errors.append("Service name is required.")
    elif len(name) > 100:
        errors.append("Service name must be at most 100 characters.")

    category_id = None
    if raw_cat:
        try:
            category_id = int(raw_cat)
        except ValueError:
            errors.append("Invalid service category selected.")
        else:
            cat_row = query(
                "SELECT category_id FROM service_categories "
                "WHERE category_id = %s AND business_id = %s",
                (category_id, business_id),
                one=True,
            )
            if cat_row is None:
                errors.append("Selected category does not belong to this business.")

    duration_min = None
    try:
        duration_min = int(raw_dur)
        if duration_min <= 0 or duration_min > 1440:
            errors.append("Duration must be between 1 and 1440 minutes.")
    except ValueError:
        errors.append("Duration must be a positive whole number of minutes.")

    price = None
    try:
        price = Decimal(raw_price)
        if price < 0 or price > Decimal("99999999.99"):
            errors.append("Price must be 0 or greater.")
        else:
            price = price.quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        errors.append("Price must be a valid number (e.g. 250.00).")

    if name and not errors:
        dup_sql = "SELECT service_id FROM services WHERE business_id = %s AND name = %s"
        dup_params = [business_id, name]
        if exclude_service_id is not None:
            dup_sql += " AND service_id <> %s"
            dup_params.append(exclude_service_id)
        if query(dup_sql, dup_params, one=True):
            errors.append("A service with this name already exists in this business.")

    cleaned = {
        "name": name,
        "description": description,
        "category_id": category_id,
        "duration_min": duration_min,
        "price": price,
    }
    return cleaned, errors


# ── FR-12: List, filter and sort services of a business ───────────────────────

@bp.route("/businesses/<int:business_id>/services")
def list_buss_service(business_id):
    business = _get_business_or_404(business_id)
    can_manage = _can_manage_business(business)

    categories = query(
        "SELECT category_id, name, description "
        "FROM service_categories "
        "WHERE business_id = %s "
        "ORDER BY name",
        (business_id,),
    )

    category_filter = (request.args.get("category_id") or "").strip()
    max_price_raw = (request.args.get("max_price") or "").strip()
    max_duration_raw = (request.args.get("max_duration") or "").strip()
    sort_key = (request.args.get("sort") or "name_asc").strip()
    if sort_key not in SORT_OPTIONS:
        sort_key = "name_asc"

    sql = (
        "SELECT s.service_id, s.category_id, sc.name AS category_name, "
        "       s.name, s.description, s.duration_min, s.price, s.is_active "
        "FROM services s "
        "LEFT JOIN service_categories sc ON sc.category_id = s.category_id "
        "WHERE s.business_id = %s"
    )
    params = [business_id]

    if not can_manage:
        sql += " AND s.is_active = TRUE"

    if category_filter == "uncategorized":
        sql += " AND s.category_id IS NULL"
    elif category_filter:
        try:
            params.append(int(category_filter))
            sql += " AND s.category_id = %s"
        except ValueError:
            flash("Invalid category filter ignored.", "warning")
            category_filter = ""

    if max_price_raw:
        try:
            max_price = Decimal(max_price_raw)
            if max_price < 0:
                raise ValueError
            sql += " AND s.price <= %s"
            params.append(max_price)
        except (InvalidOperation, ValueError):
            flash("Max price must be a non-negative number.", "warning")
            max_price_raw = ""

    if max_duration_raw:
        try:
            max_duration = int(max_duration_raw)
            if max_duration <= 0:
                raise ValueError
            sql += " AND s.duration_min <= %s"
            params.append(max_duration)
        except ValueError:
            flash("Max duration must be a positive whole number.", "warning")
            max_duration_raw = ""

    order_clause = SORT_OPTIONS[sort_key][0]
    sql += f" ORDER BY {order_clause}"
    services = query(sql, params)

    return render_template(
        "services/list.html",
        b=business,
        categories=categories,
        services=services,
        can_manage=can_manage,
        category_filter=category_filter,
        max_price=max_price_raw,
        max_duration=max_duration_raw,
        sort_key=sort_key,
        sort_options=SORT_OPTIONS,
    )


# ── FR-13: Service detail page (with avg rating + employees + FR-11 controls) ─

@bp.route("/services/<int:service_id>")
def detail(service_id):
    service = query(
        """
        SELECT s.service_id,
               s.business_id,
               s.category_id,
               sc.name                 AS category_name,
               s.name,
               s.description,
               s.duration_min,
               s.price,
               s.is_active,
               s.created_at,
               ROUND(AVG(r.rating), 2) AS avg_rating,
               COUNT(r.review_id)      AS review_count
        FROM services s
        LEFT JOIN service_categories sc ON sc.category_id = s.category_id
        LEFT JOIN appointments a        ON a.service_id = s.service_id AND a.status = 'completed'
        LEFT JOIN reviews r             ON r.appointment_id = a.appointment_id
        WHERE s.service_id = %s
        GROUP BY s.service_id, s.business_id, s.category_id, sc.name,
                 s.name, s.description, s.duration_min, s.price, s.is_active, s.created_at
        """,
        (service_id,),
        one=True,
    )
    if service is None:
        abort(404)

    business = _get_business_or_404(service["business_id"])
    can_manage = _can_manage_business(business)

    employees = query(
        """
        SELECT e.employee_id,
               u.full_name,
               e.job_title,
               e.hire_date,
               e.is_active,
               es.assigned_at,
               ROUND(AVG(r.rating), 2) AS average_rating,
               COUNT(r.review_id)      AS review_count
        FROM employees AS e
        JOIN employee_services AS es ON es.employee_id = e.employee_id
        JOIN users AS u              ON u.user_id = e.user_id
        LEFT JOIN appointments AS a  ON a.employee_id = e.employee_id AND a.status = 'completed'
        LEFT JOIN reviews AS r       ON r.appointment_id = a.appointment_id
        WHERE es.service_id = %s
          AND e.is_active = TRUE
          AND u.is_active = TRUE
        GROUP BY e.employee_id, u.full_name, e.job_title, e.hire_date, e.is_active, es.assigned_at
        ORDER BY u.full_name, e.employee_id
        """,
        (service_id,),
    )

    available_employees = []
    if can_manage:
        available_employees = query(
            """
            SELECT e.employee_id, u.full_name, e.job_title
            FROM employees e
            JOIN users u ON u.user_id = e.user_id
            WHERE e.business_id = %s
              AND e.is_active = TRUE
              AND u.is_active = TRUE
              AND NOT EXISTS (
                  SELECT 1
                  FROM employee_services es
                  WHERE es.employee_id = e.employee_id
                    AND es.service_id = %s
              )
            ORDER BY u.full_name, e.employee_id
            """,
            (service["business_id"], service_id),
        )

    return render_template(
        "services/detail.html",
        s=service,
        b=business,
        employees=employees,
        available_employees=available_employees,
        can_manage=can_manage,
    )


# ── FR-08: Create, edit and delete services ───────────────────────────────────

@bp.route("/businesses/<int:business_id>/services/create", methods=["GET", "POST"])
@roles_required("owner", "admin")
def create_service(business_id):
    business = _require_manage_business(business_id)
    categories = query(
        "SELECT category_id, name FROM service_categories "
        "WHERE business_id = %s ORDER BY name",
        (business_id,),
    )

    if request.method == "POST":
        cleaned, errors = _validate_service_form(business_id, request.form)
        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "services/create.html", b=business, categories=categories, form=request.form
            )

        try:
            service_id = execute(
                "INSERT INTO services (business_id, category_id, name, description, duration_min, price) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (
                    business_id,
                    cleaned["category_id"],
                    cleaned["name"],
                    cleaned["description"],
                    cleaned["duration_min"],
                    cleaned["price"],
                ),
            )
        except mysql.connector.IntegrityError:
            flash("Could not create service (duplicate name or invalid reference).", "danger")
            return render_template(
                "services/create.html", b=business, categories=categories, form=request.form
            )

        flash(f"Service '{cleaned['name']}' created.", "success")
        return redirect(url_for("services.detail", service_id=service_id))

    return render_template("services/create.html", b=business, categories=categories, form={})


@bp.route("/services/<int:service_id>/edit", methods=["GET", "POST"])
@roles_required("owner", "admin")
def edit_service(service_id):
    service = query(
        "SELECT service_id, business_id, category_id, name, description, duration_min, price, is_active "
        "FROM services WHERE service_id = %s",
        (service_id,),
        one=True,
    )
    if service is None:
        abort(404)

    business = _require_manage_business(service["business_id"])
    categories = query(
        "SELECT category_id, name FROM service_categories "
        "WHERE business_id = %s ORDER BY name",
        (business["business_id"],),
    )

    if request.method == "POST":
        cleaned, errors = _validate_service_form(
            business["business_id"], request.form, exclude_service_id=service_id
        )
        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "services/edit.html",
                b=business,
                s=service,
                categories=categories,
                form=request.form,
            )

        try:
            execute(
                "UPDATE services "
                "SET category_id = %s, name = %s, description = %s, duration_min = %s, price = %s "
                "WHERE service_id = %s AND business_id = %s",
                (
                    cleaned["category_id"],
                    cleaned["name"],
                    cleaned["description"],
                    cleaned["duration_min"],
                    cleaned["price"],
                    service_id,
                    business["business_id"],
                ),
            )
        except mysql.connector.IntegrityError:
            flash("Could not update service (duplicate name or invalid reference).", "danger")
            return render_template(
                "services/edit.html",
                b=business,
                s=service,
                categories=categories,
                form=request.form,
            )

        flash(f"Service '{cleaned['name']}' updated.", "success")
        return redirect(url_for("services.detail", service_id=service_id))

    form = {
        "name": service["name"],
        "category_id": "" if service["category_id"] is None else str(service["category_id"]),
        "description": service["description"] or "",
        "duration_min": str(service["duration_min"]),
        "price": f"{service['price']:.2f}",
    }
    return render_template(
        "services/edit.html", b=business, s=service, categories=categories, form=form
    )


@bp.route("/services/<int:service_id>/delete", methods=["POST"])
@roles_required("owner", "admin")
def delete_service(service_id):
    service = query(
        "SELECT service_id, business_id, name FROM services WHERE service_id = %s",
        (service_id,),
        one=True,
    )
    if service is None:
        abort(404)

    business = _require_manage_business(service["business_id"])
    has_appts = query(
        "SELECT EXISTS (SELECT 1 FROM appointments WHERE service_id = %s) AS has_appts",
        (service_id,),
        one=True,
    )["has_appts"]

    if has_appts:
        execute(
            "UPDATE services SET is_active = FALSE WHERE service_id = %s",
            (service_id,),
        )
        flash(
            f"Service '{service['name']}' has appointment history, so it was deactivated instead of deleted.",
            "warning",
        )
    else:
        execute("DELETE FROM services WHERE service_id = %s", (service_id,))
        flash(f"Service '{service['name']}' deleted.", "success")

    return redirect(url_for("services.list_buss_service", business_id=business["business_id"]))


# ── FR-10: Activate / deactivate a service ────────────────────────────────────

@bp.route("/services/<int:service_id>/toggle", methods=["POST"])
@roles_required("owner", "admin")
def toggle_service(service_id):
    service = query(
        "SELECT service_id, business_id, name, is_active FROM services WHERE service_id = %s",
        (service_id,),
        one=True,
    )
    if service is None:
        abort(404)

    _require_manage_business(service["business_id"])
    new_state = not bool(service["is_active"])
    execute(
        "UPDATE services SET is_active = %s WHERE service_id = %s",
        (new_state, service_id),
    )
    state_label = "activated" if new_state else "deactivated"
    flash(f"Service '{service['name']}' {state_label}.", "info")
    return redirect(_safe_next_url(url_for("services.detail", service_id=service_id)))


# ── FR-09: Manage service categories ──────────────────────────────────────────

@bp.route("/businesses/<int:business_id>/categories", methods=["GET", "POST"])
@roles_required("owner", "admin")
def manage_categories(business_id):
    business = _require_manage_business(business_id)

    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        description = (request.form.get("description") or "").strip() or None

        errors = []
        if not name:
            errors.append("Category name is required.")
        elif len(name) > 60:
            errors.append("Category name must be at most 60 characters.")
        if description and len(description) > 255:
            errors.append("Description must be at most 255 characters.")
        if not errors and query(
            "SELECT category_id FROM service_categories WHERE business_id = %s AND name = %s",
            (business_id, name),
            one=True,
        ):
            errors.append("A category with that name already exists for this business.")

        if errors:
            for err in errors:
                flash(err, "danger")
        else:
            try:
                execute(
                    "INSERT INTO service_categories (business_id, name, description) "
                    "VALUES (%s, %s, %s)",
                    (business_id, name, description),
                )
                flash(f"Category '{name}' created.", "success")
            except mysql.connector.IntegrityError:
                flash("A category with that name already exists.", "danger")
        return redirect(url_for("services.manage_categories", business_id=business_id))

    categories = query(
        """
        SELECT sc.category_id,
               sc.name,
               sc.description,
               COUNT(s.service_id) AS service_count
        FROM service_categories sc
        LEFT JOIN services s ON s.category_id = sc.category_id
        WHERE sc.business_id = %s
        GROUP BY sc.category_id, sc.name, sc.description
        ORDER BY sc.name
        """,
        (business_id,),
    )
    return render_template("services/categories.html", b=business, categories=categories)


@bp.route("/categories/<int:category_id>/edit", methods=["POST"])
@roles_required("owner", "admin")
def edit_category(category_id):
    cat = query(
        "SELECT category_id, business_id, name FROM service_categories WHERE category_id = %s",
        (category_id,),
        one=True,
    )
    if cat is None:
        abort(404)

    business = _require_manage_business(cat["business_id"])
    name = (request.form.get("name") or "").strip()
    description = (request.form.get("description") or "").strip() or None

    errors = []
    if not name:
        errors.append("Category name is required.")
    elif len(name) > 60:
        errors.append("Category name must be at most 60 characters.")
    if description and len(description) > 255:
        errors.append("Description must be at most 255 characters.")
    if not errors and query(
        "SELECT category_id FROM service_categories "
        "WHERE business_id = %s AND name = %s AND category_id <> %s",
        (business["business_id"], name, category_id),
        one=True,
    ):
        errors.append("Another category with that name already exists.")

    if errors:
        for err in errors:
            flash(err, "danger")
    else:
        execute(
            "UPDATE service_categories SET name = %s, description = %s "
            "WHERE category_id = %s AND business_id = %s",
            (name, description, category_id, business["business_id"]),
        )
        flash(f"Category '{name}' updated.", "success")

    return redirect(url_for("services.manage_categories", business_id=business["business_id"]))


@bp.route("/categories/<int:category_id>/delete", methods=["POST"])
@roles_required("owner", "admin")
def delete_category(category_id):
    cat = query(
        "SELECT category_id, business_id, name FROM service_categories WHERE category_id = %s",
        (category_id,),
        one=True,
    )
    if cat is None:
        abort(404)

    business = _require_manage_business(cat["business_id"])
    execute(
        "DELETE FROM service_categories WHERE category_id = %s AND business_id = %s",
        (category_id, business["business_id"]),
    )
    flash(
        f"Category '{cat['name']}' deleted. Any services in it are now uncategorized.",
        "info",
    )
    return redirect(url_for("services.manage_categories", business_id=business["business_id"]))


# ── FR-11: Assign / remove employees for a service ────────────────────────────

@bp.route("/services/<int:service_id>/employees/assign", methods=["POST"])
@roles_required("owner", "admin")
def assign_employee(service_id):
    service = query(
        "SELECT service_id, business_id, name FROM services WHERE service_id = %s",
        (service_id,),
        one=True,
    )
    if service is None:
        abort(404)

    _require_manage_business(service["business_id"])
    raw_emp = (request.form.get("employee_id") or "").strip()
    try:
        employee_id = int(raw_emp)
    except ValueError:
        flash("Please select a valid employee.", "danger")
        return redirect(url_for("services.detail", service_id=service_id))

    emp = query(
        "SELECT e.employee_id, u.full_name "
        "FROM employees e "
        "JOIN users u ON u.user_id = e.user_id "
        "WHERE e.employee_id = %s AND e.business_id = %s "
        "  AND e.is_active = TRUE AND u.is_active = TRUE",
        (employee_id, service["business_id"]),
        one=True,
    )
    if emp is None:
        flash("Selected employee is not an active staff member of this business.", "danger")
        return redirect(url_for("services.detail", service_id=service_id))

    try:
        execute(
            "INSERT INTO employee_services (employee_id, service_id) VALUES (%s, %s)",
            (employee_id, service_id),
        )
        flash(f"Assigned {emp['full_name']} to '{service['name']}'.", "success")
    except mysql.connector.IntegrityError:
        flash(f"{emp['full_name']} is already assigned to this service.", "warning")

    return redirect(url_for("services.detail", service_id=service_id))


@bp.route("/services/<int:service_id>/employees/<int:employee_id>/remove", methods=["POST"])
@roles_required("owner", "admin")
def remove_employee(service_id, employee_id):
    service = query(
        "SELECT service_id, business_id, name FROM services WHERE service_id = %s",
        (service_id,),
        one=True,
    )
    if service is None:
        abort(404)

    _require_manage_business(service["business_id"])
    execute(
        "DELETE FROM employee_services WHERE employee_id = %s AND service_id = %s",
        (employee_id, service_id),
    )
    flash("Employee assignment removed.", "info")
    return redirect(url_for("services.detail", service_id=service_id))


# ── FR-14: Service report (Q-03 revenue + Q-04 unbooked services) ─────────────

@bp.route("/businesses/<int:business_id>/services/report")
@roles_required("owner", "admin")
def service_report(business_id):
    business = _require_manage_business(business_id)

    today = date.today()
    default_start = today - timedelta(days=180)
    start_raw = (request.args.get("start_date") or default_start.isoformat()).strip()
    end_raw = (request.args.get("end_date") or today.isoformat()).strip()

    try:
        start_date = date.fromisoformat(start_raw)
        end_date = date.fromisoformat(end_raw)
    except ValueError:
        flash("Invalid date format. Using default 180-day window.", "warning")
        start_date, end_date = default_start, today
        start_raw, end_raw = start_date.isoformat(), end_date.isoformat()

    if start_date > end_date:
        flash("Start date must be on or before end date.", "danger")
        revenue_rows = []
    else:
        revenue_rows = query(_Q03_REVENUE_SQL, (start_date, end_date, business_id))

    unbooked_rows = query(_Q04_UNBOOKED_SQL, (business_id,))

    total_bookings = sum(int(r["completed_bookings"]) for r in revenue_rows)
    total_revenue = sum((Decimal(r["total_revenue"]) for r in revenue_rows), Decimal("0.00"))

    return render_template(
        "services/report.html",
        b=business,
        start_date=start_raw,
        end_date=end_raw,
        revenue_rows=revenue_rows,
        unbooked_rows=unbooked_rows,
        total_bookings=total_bookings,
        total_revenue=total_revenue,
    )
