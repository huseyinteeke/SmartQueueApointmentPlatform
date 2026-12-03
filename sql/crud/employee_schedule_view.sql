-- FR-20: View your weekly shifts and today's appointments.
USE smartqueue;

-- Pick a demo employee who has at least one saved shift.
-- In Flask, this value will come from the signed-in user's session.
SET @employee_user_id = (
    SELECT u.user_id
    FROM users AS u
    JOIN employees AS e ON e.user_id = u.user_id
    WHERE u.role = 'employee'
      AND u.is_active = TRUE
      AND e.is_active = TRUE
      AND EXISTS (
          SELECT 1
          FROM employee_schedules AS es
          WHERE es.employee_id = e.employee_id
      )
    ORDER BY e.employee_id
    LIMIT 1
);

-- 1. Weekly shifts. The project stores Monday as 0 and Sunday as 6.
SELECT es.day_of_week, es.start_time, es.end_time
FROM employee_schedules AS es
JOIN employees AS e ON e.employee_id = es.employee_id
WHERE e.user_id = @employee_user_id
ORDER BY es.day_of_week, es.start_time;

-- 2. Today's appointments, earliest first.
SELECT
    a.appointment_id,
    s.name AS service_name,
    a.start_time,
    a.end_time,
    a.status
FROM appointments AS a
JOIN employees AS e ON e.employee_id = a.employee_id
JOIN services AS s ON s.service_id = a.service_id
WHERE e.user_id = @employee_user_id
  AND a.appointment_date = CURRENT_DATE
ORDER BY a.start_time, a.appointment_id;