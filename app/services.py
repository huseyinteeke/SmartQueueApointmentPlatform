"""Service view pages (FR-12)."""
from flask import Blueprint, abort, render_template, request

from app.db import query

bp = Blueprint("services", __name__,)

@bp.route("/businesses/<int:business_id>/services")
def list_buss_service(business_id):
    business = query(
        "SELECT business_id, name "
        "FROM businesses "
        "WHERE business_id = %s",(business_id,), one=True)

    categories = query(
        "SELECT category_id, name, description "
        "FROM service_categories "
        "WHERE business_id = %s ORDER BY name",(business_id,),
        )
    services = query(
        "SELECT service_id, category_id, name, description, duration_min, price,is_active "
        "FROM services "
        "WHERE business_id = %s ORDER BY name",(business_id,),)

    by_cat = {}
    for s in services:
        by_cat.setdefault(s["category_id"], []).append(s)
    for c in categories:
        c["services"] = by_cat.get(c["category_id"], [])

    if business is None:
        abort(404)
    return render_template("services/list.html", categories=categories, b=business, services=services)

@bp.route("/services/<int:service_id>")
def detail(service_id):
    service = query(
        "SELECT business_id, category_id, name, description, duration_min, price, is_active, created_at "
        "FROM services "
        "WHERE service_id = %s", (service_id,), one=True
    )

    category = query(
        "SELECT name "
        "FROM service_categories "
        "WHERE category_id = (SELECT category_id FROM services WHERE service_id = %s)",
        (service_id,), one=True
    )

    employees = query(
        """
        SELECT
            e.employee_id,
            u.full_name,
            e.job_title,
            e.hire_date,
            e.is_active,
            ROUND(AVG(r.rating), 2) AS average_rating
        FROM employees AS e
        JOIN employee_services AS es ON es.employee_id = e.employee_id
        JOIN users AS u ON u.user_id = e.user_id
        LEFT JOIN appointments AS a
            ON a.employee_id = e.employee_id
           AND a.status = 'completed'
        LEFT JOIN reviews AS r ON r.appointment_id = a.appointment_id
        WHERE es.service_id = %s
          AND e.is_active = TRUE
        GROUP BY e.employee_id, u.full_name, e.job_title, e.hire_date, e.is_active
        ORDER BY u.full_name, e.employee_id
        """,
        (service_id,),
    )
    return render_template("services/detail.html", s=service, employees=employees, c=category)
