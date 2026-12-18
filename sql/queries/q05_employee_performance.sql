-- Q-05: Employee completed appointments, no-shows and average ratings (FR-21).
USE smartqueue;

-- Demo inputs. Replace these values to run the report for a specific owner and date range.
SET @business_id = (
    SELECT b.business_id
    FROM businesses AS b
    JOIN employees AS e ON e.business_id = b.business_id
    ORDER BY b.business_id, e.employee_id
    LIMIT 1
);
SET @owner_user_id = (
    SELECT o.user_id
    FROM business_owners AS o
    JOIN businesses AS b ON b.owner_id = o.owner_id
    WHERE b.business_id = @business_id
);
SET @start_date = CURRENT_DATE - INTERVAL 29 DAY;
SET @end_date = CURRENT_DATE;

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
    AND a.appointment_date BETWEEN @start_date AND @end_date
LEFT JOIN reviews AS r ON r.appointment_id = a.appointment_id AND a.status = 'completed'
WHERE o.user_id = @owner_user_id AND b.business_id = @business_id
GROUP BY e.employee_id, u.full_name, e.job_title, e.is_active
ORDER BY u.full_name, e.employee_id;
