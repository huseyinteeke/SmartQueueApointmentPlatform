"""Owner reports for employee performance (FR-21, Q-05 and Q-06)."""
from datetime import date, timedelta

from flask import Blueprint, abort, g, render_template, request

from app.auth import roles_required
from app.db import query

bp = Blueprint("employee_reports", __name__)

PERFORMANCE_SQL = """
SELECT e.employee_id,
       u.full_name AS employee_name,
       e.job_title,
       e.is_active,
       COUNT(CASE WHEN a.status = 'completed' THEN 1 END) AS completed_count,
       COUNT(CASE WHEN a.status = 'no_show' THEN 1 END) AS no_show_count,
       COUNT(r.review_id) AS review_count,
       ROUND(AVG(r.rating), 2) AS average_rating
FROM employees AS e
JOIN users AS u ON u.user_id = e.user_id
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
LEFT JOIN appointments AS a ON a.employee_id = e.employee_id
    AND a.status IN ('completed', 'no_show')
    AND a.appointment_date BETWEEN %(start_date)s AND %(end_date)s
LEFT JOIN reviews AS r ON r.appointment_id = a.appointment_id AND a.status = 'completed'
WHERE o.user_id = %(owner_user_id)s AND b.business_id = %(business_id)s
GROUP BY e.employee_id, u.full_name, e.job_title, e.is_active
ORDER BY u.full_name, e.employee_id
"""

ABOVE_AVERAGE_SQL = """
WITH rated_appointments AS (
    SELECT b.business_id,
           b.name AS business_name,
           e.employee_id,
           u.full_name AS employee_name,
           r.rating
    FROM reviews AS r
    JOIN appointments AS a ON a.appointment_id = r.appointment_id
    JOIN employees AS e ON e.employee_id = a.employee_id
    JOIN users AS u ON u.user_id = e.user_id
    JOIN businesses AS b ON b.business_id = e.business_id
    JOIN business_owners AS o ON o.owner_id = b.owner_id
    WHERE o.user_id = %(owner_user_id)s AND b.business_id = %(business_id)s
      AND a.status = 'completed'
      AND a.appointment_date BETWEEN %(start_date)s AND %(end_date)s
)
SELECT ra.business_id,
       ra.business_name,
       ra.employee_id,
       ra.employee_name,
       COUNT(*) AS review_count,
       ROUND(AVG(ra.rating), 2) AS employee_average_rating,
       ROUND((
           SELECT AVG(br.rating)
           FROM rated_appointments AS br
           WHERE br.business_id = ra.business_id
       ), 2) AS business_average_rating
FROM rated_appointments AS ra
GROUP BY ra.business_id, ra.business_name, ra.employee_id, ra.employee_name
HAVING AVG(ra.rating) > (
    SELECT AVG(br.rating)
    FROM rated_appointments AS br
    WHERE br.business_id = ra.business_id
)
ORDER BY employee_average_rating DESC, ra.employee_name, ra.employee_id
"""


def get_employee_reports(owner_user_id, start_date, end_date, business_id):
    params = {
        "owner_user_id": owner_user_id,
        "business_id": business_id,
        "start_date": start_date,
        "end_date": end_date,
    }
    return {
        "performance": query(PERFORMANCE_SQL, params),
        "above_average": query(ABOVE_AVERAGE_SQL, params),
    }


@bp.route("/businesses/<int:business_id>/employees/report")
@roles_required("owner")
def report(business_id):
    business = query(
        "SELECT b.business_id, b.name "
        "FROM businesses AS b JOIN business_owners AS o ON o.owner_id = b.owner_id "
        "WHERE b.business_id = %s AND o.user_id = %s AND b.is_active = TRUE",
        (business_id, g.user["user_id"]), one=True,
    )
    if business is None:
        abort(404)

    today = date.today()
    start_date = request.args.get("start_date", (today - timedelta(days=29)).isoformat())
    end_date = request.args.get("end_date", today.isoformat())
    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
        if start.isoformat() != start_date or end.isoformat() != end_date or start.year < 1000:
            raise ValueError
    except ValueError:
        error = "Enter valid start and end dates."
    else:
        error = "End date must be on or after start date." if end < start else None

    if error:
        return render_template(
            "employees/report.html", b=business, start_date=start_date, end_date=end_date, error=error,
        ), 400

    reports = get_employee_reports(g.user["user_id"], start, end, business_id)
    return render_template(
        "employees/report.html", b=business, start_date=start_date, end_date=end_date, **reports,
    )
