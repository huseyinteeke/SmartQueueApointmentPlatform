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

@bp.route("/services/<int:business_id>")
def detail(service_id):
    return
