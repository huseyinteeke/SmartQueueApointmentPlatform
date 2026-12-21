-- FR-18: A business owner records and removes employee time off.
USE smartqueue;

-- Pick an active employee and their owner for the demo.
SET @employee_id = NULL;
SET @owner_user_id = NULL;

SELECT e.employee_id, o.user_id
INTO @employee_id, @owner_user_id
FROM employees AS e
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
WHERE e.is_active = TRUE
ORDER BY e.employee_id
LIMIT 1;

SET @start_date = CURRENT_DATE + INTERVAL 15 DAY;
SET @end_date = @start_date + INTERVAL 2 DAY;

START TRANSACTION;

-- Lock this employee while checking dates and making the change.
SELECT employee_id
FROM employees
WHERE employee_id = @employee_id
FOR UPDATE;

-- Leave dates are inclusive. Sharing even one day counts as an overlap.
SELECT COUNT(*) INTO @overlap_count
FROM employee_time_off
WHERE employee_id = @employee_id
  AND start_date <= @end_date
  AND end_date >= @start_date;

-- Add leave only for the owner's employee and if the dates are free.
INSERT INTO employee_time_off (employee_id, start_date, end_date, reason, note)
SELECT e.employee_id, @start_date, @end_date, 'vacation', 'Family trip'
FROM employees AS e
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
WHERE e.employee_id = @employee_id
  AND o.user_id = @owner_user_id
  AND @end_date >= @start_date
  AND @overlap_count = 0
  AND NOT EXISTS (
      SELECT 1
      FROM appointments AS a
      WHERE a.employee_id = e.employee_id
        AND a.status = 'confirmed'
        AND a.appointment_date BETWEEN @start_date AND @end_date
  );

SET @rows_added = ROW_COUNT();
SET @time_off_id = IF(@rows_added = 1, LAST_INSERT_ID(), NULL);

SELECT @rows_added AS periods_added;

SELECT time_off_id, employee_id, start_date, end_date, reason, note
FROM employee_time_off
WHERE time_off_id = @time_off_id;

-- Remove only the period this demo inserted, with the same ownership check.
DELETE t
FROM employee_time_off AS t
JOIN employees AS e ON e.employee_id = t.employee_id
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
WHERE t.time_off_id = @time_off_id
  AND e.employee_id = @employee_id
  AND o.user_id = @owner_user_id;

SELECT ROW_COUNT() AS periods_removed;

ROLLBACK;