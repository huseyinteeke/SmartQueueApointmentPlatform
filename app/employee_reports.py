from app.db import query


PERFORMANCE_SQL = """
Paste the main SELECT from q05_employee_performance.sql here.
"""

ABOVE_AVERAGE_SQL = """
Paste the WITH rated_appointments AS (...) and its final SELECT
from q06_employees_above_business_average.sql here.
"""


def get_employee_reports(owner_user_id, start_date, end_date):
    params = {
        "owner_user_id": owner_user_id,
        "start_date": start_date,
        "end_date": end_date,
    }
    return {
        "performance": query(PERFORMANCE_SQL, params),
        "above_average": query(ABOVE_AVERAGE_SQL, params),
    }