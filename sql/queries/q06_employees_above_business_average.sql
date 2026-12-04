-- Q-06: Employees rated above their business average (FR-19, FR-21) Daniel
USE smartqueue;

SET @owner_user_id = (
    SELECT o.user_id
    FROM business_owners AS o
    JOIN businesses AS b ON b.owner_id = o.owner_id
    JOIN employees AS e ON e.business_id = b.business_id
    ORDER BY o.user_id, e.employee_id
    LIMIT 1
);

SET @start_date = CURRENT_DATE - INTERVAL 180 DAY;
SET @end_date = CURRENT_DATE;

WITH rated_appointments AS (
    SELECT
        b.business_id,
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
    WHERE o.user_id = @owner_user_id
      AND a.appointment_date BETWEEN @start_date AND @end_date
)
SELECT
    ra.business_id,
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
ORDER BY ra.business_name, employee_average_rating DESC, ra.employee_id;