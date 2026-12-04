-- CRUD operations on appointments (Yunus Kaan Öztürk)
-- Covers FR-22, FR-23, FR-24, FR-25, FR-26 and NFR-10, NFR-11, NFR-12.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick an active customer and an active employee-service pair from the seeded data
SELECT user_id INTO @customer_id
FROM users
WHERE role = 'customer' AND is_active = TRUE
ORDER BY user_id
LIMIT 1;

SELECT e.employee_id, s.service_id, s.duration_min, b.business_id, bo.user_id
INTO @employee_id, @service_id, @duration_min, @business_id, @owner_user_id
FROM employee_services ev
JOIN employees e        ON e.employee_id = ev.employee_id
JOIN users u            ON u.user_id = e.user_id
JOIN services s         ON s.service_id = ev.service_id
JOIN businesses b       ON b.business_id = e.business_id
JOIN business_owners bo ON bo.owner_id = b.owner_id
WHERE e.is_active = TRUE
  AND u.is_active = TRUE
  AND s.is_active = TRUE
  AND b.is_active = TRUE
ORDER BY e.employee_id, s.service_id
LIMIT 1;

-- Pick a future weekday outside the seeded 14-day window so the demo slot is free
SET @base_date = DATE_ADD(CURDATE(), INTERVAL 21 DAY);
SET @extra_days = CASE WEEKDAY(@base_date)
    WHEN 5 THEN 2
    WHEN 6 THEN 1
    ELSE 0
END;
SET @booking_date = DATE_ADD(@base_date, INTERVAL @extra_days DAY);
SET @start_time = TIME('10:00:00');
SET @end_time   = ADDTIME(@start_time, SEC_TO_TIME(@duration_min * 60));


-- C: book an appointment in one transaction with employee row lock (FR-22, NFR-10, NFR-11)
START TRANSACTION;

-- Lock the employee row so concurrent bookings for the same employee cannot double-book
SELECT employee_id
FROM employees
WHERE employee_id = @employee_id AND is_active = TRUE
FOR UPDATE;

-- Verify no overlapping confirmed appointment exists for this employee on that date
SELECT COUNT(*) INTO @overlap_count
FROM appointments
WHERE employee_id = @employee_id
  AND appointment_date = @booking_date
  AND status = 'confirmed'
  AND start_time < @end_time
  AND end_time   > @start_time;

-- Insert only when there is no overlap and copy the current service price into booked_price
INSERT INTO appointments (
    customer_id, employee_id, service_id,
    appointment_date, start_time, end_time,
    booked_price, status
)
SELECT
    @customer_id, @employee_id, s.service_id,
    @booking_date, @start_time, @end_time,
    s.price, 'confirmed'
FROM services s
WHERE s.service_id = @service_id
  AND s.is_active = TRUE
  AND @overlap_count = 0;

SET @appointment_id = LAST_INSERT_ID();
COMMIT;


-- R: customer views upcoming and past appointments with review flag (FR-23, FR-26)
SELECT a.appointment_id,
       b.name            AS business_name,
       s.name            AS service_name,
       u_emp.full_name   AS employee_name,
       a.appointment_date,
       a.start_time,
       a.end_time,
       a.booked_price,
       a.status,
       (r.review_id IS NOT NULL) AS is_reviewed
FROM appointments a
JOIN services s     ON s.service_id = a.service_id
JOIN businesses b   ON b.business_id = s.business_id
JOIN employees e    ON e.employee_id = a.employee_id
JOIN users u_emp    ON u_emp.user_id = e.user_id
LEFT JOIN reviews r ON r.appointment_id = a.appointment_id
WHERE a.customer_id = @customer_id
ORDER BY a.appointment_date DESC, a.start_time DESC
LIMIT 20;


-- R: business owner views the appointment schedule for their business (FR-25)
SELECT a.appointment_id,
       a.appointment_date,
       a.start_time,
       a.end_time,
       u_cust.full_name AS customer_name,
       u_emp.full_name  AS employee_name,
       s.name           AS service_name,
       a.booked_price,
       a.status
FROM appointments a
JOIN users u_cust       ON u_cust.user_id = a.customer_id
JOIN employees e        ON e.employee_id = a.employee_id
JOIN users u_emp        ON u_emp.user_id = e.user_id
JOIN services s         ON s.service_id = a.service_id
JOIN businesses b       ON b.business_id = s.business_id
JOIN business_owners bo ON bo.owner_id = b.owner_id
WHERE b.business_id = @business_id
  AND bo.user_id = @owner_user_id
ORDER BY a.appointment_date DESC, a.start_time DESC
LIMIT 20;


-- U: reschedule an appointment inside a transaction (at least 2 hours before start, excluding self) (FR-23, NFR-10)
SET @new_start = TIME('11:00:00');
SET @new_end   = ADDTIME(@new_start, SEC_TO_TIME(@duration_min * 60));

START TRANSACTION;

SELECT employee_id
FROM employees
WHERE employee_id = @employee_id AND is_active = TRUE
FOR UPDATE;

SELECT COUNT(*) INTO @resched_overlap
FROM appointments
WHERE employee_id = @employee_id
  AND appointment_date = @booking_date
  AND status = 'confirmed'
  AND appointment_id <> @appointment_id
  AND start_time < @new_end
  AND end_time   > @new_start;

UPDATE appointments
SET start_time = @new_start,
    end_time   = @new_end
WHERE appointment_id = @appointment_id
  AND customer_id = @customer_id
  AND status = 'confirmed'
  AND @resched_overlap = 0
  AND TIMESTAMP(appointment_date, start_time) >= DATE_ADD(NOW(), INTERVAL 2 HOUR);

COMMIT;


-- U: owner/employee updates appointment status (FR-24)
UPDATE appointments a
JOIN services s         ON s.service_id = a.service_id
JOIN businesses b       ON b.business_id = s.business_id
JOIN business_owners bo ON bo.owner_id = b.owner_id
SET a.status = 'confirmed'
WHERE a.appointment_id = @appointment_id
  AND bo.user_id = @owner_user_id;


-- U (soft cancel): customer cancels an appointment at least 2 hours before start (FR-23, NFR-12)
-- D (delete): physical deletion is intentionally NOT allowed so history and revenue reports stay intact (NFR-12).
UPDATE appointments
SET status = 'cancelled'
WHERE appointment_id = @appointment_id
  AND customer_id = @customer_id
  AND status = 'confirmed'
  AND TIMESTAMP(appointment_date, start_time) >= DATE_ADD(NOW(), INTERVAL 2 HOUR);