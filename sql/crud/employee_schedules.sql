-- FR-17: An owner adds a weekly shift for an employee.
USE smartqueue;

-- Demo inputs: pick an active employee with an open day and no shift that day.
SET @employee_id = NULL;
SET @owner_user_id = NULL;
SET @day = NULL;
SET @start_time = NULL;
SET @end_time = NULL;

SELECT e.employee_id, o.user_id, h.day_of_week, h.open_time, h.close_time
INTO @employee_id, @owner_user_id, @day, @start_time, @end_time
FROM employees AS e
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
JOIN business_hours AS h ON h.business_id = b.business_id
LEFT JOIN employee_schedules AS es
    ON es.employee_id = e.employee_id
   AND es.day_of_week = h.day_of_week
WHERE e.is_active = TRUE
  AND h.is_closed = FALSE
  AND es.schedule_id IS NULL
ORDER BY e.employee_id, h.day_of_week
LIMIT 1;

START TRANSACTION;

-- Lock the employee while checking and adding the shift.
SELECT employee_id
FROM employees
WHERE employee_id = @employee_id
FOR UPDATE;

SELECT COUNT(*) INTO @overlap_count
FROM employee_schedules
WHERE employee_id = @employee_id
  AND day_of_week = @day
  AND start_time < @end_time
  AND end_time > @start_time;

INSERT INTO employee_schedules (employee_id, day_of_week, start_time, end_time)
SELECT e.employee_id, @day, @start_time, @end_time
FROM employees AS e
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
JOIN business_hours AS h
    ON h.business_id = b.business_id
   AND h.day_of_week = @day
WHERE e.employee_id = @employee_id
  AND o.user_id = @owner_user_id
  AND h.is_closed = FALSE
  AND @start_time >= h.open_time
  AND @end_time <= h.close_time
  AND @start_time < @end_time
  AND @overlap_count = 0;

SELECT ROW_COUNT() AS shifts_added;

SELECT schedule_id, employee_id, day_of_week, start_time, end_time
FROM employee_schedules
WHERE employee_id = @employee_id
  AND day_of_week = @day
ORDER BY start_time;

ROLLBACK;