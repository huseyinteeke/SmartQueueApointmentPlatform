"""Business search and business page (FR-05, FR-06), raw SQL only."""
from flask import Blueprint, abort, render_template, request

from app.db import query

bp = Blueprint("businesses", __name__, url_prefix="/businesses")

CATEGORY_LABELS = {
    "hair_salon": "Hair salon",
    "barber": "Barber",
    "beauty_center": "Beauty center",
    "repair_shop": "Repair shop",
    "service_center": "Service center",
    "other": "Other",
}
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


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
        "       u.full_name AS owner_name "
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
    # mysql-connector returns TIME columns as timedelta, so format them as HH:MM here
    hhmm = lambda td: f"{td.seconds // 3600:02d}:{td.seconds % 3600 // 60:02d}"
    for h in hours:
        h["text"] = "Closed" if h["is_closed"] else f"{hhmm(h['open_time'])} to {hhmm(h['close_time'])}"
    return render_template("businesses/detail.html", b=business, hours=hours,
                           categories=CATEGORY_LABELS, day_names=DAY_NAMES)
