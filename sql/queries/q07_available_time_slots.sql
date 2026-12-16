-- Q-07: Available time slots for a service, an employee and a date (FR-05, FR-10, FR-18, FR-22), Yunus Kaan Öztürk
-- Uses WITH RECURSIVE to generate 15-minute candidate start times inside the overlap of the employee's shift
-- and the business opening hours, then removes dates covered by time off and times overlapping confirmed appointments.
-- Needs employee_schedules seed data to return rows.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick an active employee who has a schedule and performs an active service
SELECT es.employee_id, ev.service_id
INTO @employee_id, @service_id
FROM employee_schedules es
JOIN employees e          ON e.employee_id = es.employee_id AND e.is_active = TRUE
JOIN users u              ON u.user_id = e.user_id AND u.is_active = TRUE
JOIN employee_services ev ON ev.employee_id = e.employee_id
JOIN services s           ON s.service_id = ev.service_id AND s.is_active = TRUE
JOIN business_hours bh    ON bh.business_id = e.business_id
                         AND bh.day_of_week = es.day_of_week
                         AND bh.is_closed = FALSE
ORDER BY es.employee_id, ev.service_id
LIMIT 1;

-- Pick the next upcoming date that matches one of this employee's scheduled weekdays
SELECT DATE_ADD(
           DATE_ADD(CURDATE(), INTERVAL 1 DAY),
           INTERVAL ((es.day_of_week - WEEKDAY(DATE_ADD(CURDATE(), INTERVAL 1 DAY)) + 7) % 7) DAY
       )
INTO @target_date
FROM employee_schedules es
WHERE es.employee_id = @employee_id
LIMIT 1;

WITH RECURSIVE
shift_windows AS (
    SELECT e.employee_id,
           s.duration_min,
           TIMESTAMP(@target_date, GREATEST(es.start_time, bh.open_time)) AS slot_start_dt,
           TIMESTAMP(@target_date, LEAST(es.end_time, bh.close_time))     AS win_end_dt
    FROM employees e
    JOIN users u               ON u.user_id = e.user_id
    JOIN businesses b          ON b.business_id = e.business_id
    JOIN employee_services ev  ON ev.employee_id = e.employee_id
    JOIN services s            ON s.service_id = ev.service_id
                              AND s.business_id = e.business_id
    JOIN employee_schedules es ON es.employee_id = e.employee_id
                              AND es.day_of_week = WEEKDAY(@target_date)
    JOIN business_hours bh     ON bh.business_id = e.business_id
                              AND bh.day_of_week = WEEKDAY(@target_date)
    WHERE e.employee_id = @employee_id
      AND s.service_id  = @service_id
      AND b.is_active   = TRUE
      AND e.is_active   = TRUE
      AND u.is_active   = TRUE
      AND s.is_active   = TRUE
      AND bh.is_closed  = FALSE
      AND GREATEST(es.start_time, bh.open_time) < LEAST(es.end_time, bh.close_time)
),
candidate_slots AS (
    SELECT employee_id,
           duration_min,
           slot_start_dt,
           DATE_ADD(slot_start_dt, INTERVAL duration_min MINUTE) AS slot_end_dt,
           win_end_dt
    FROM shift_windows
    WHERE DATE_ADD(slot_start_dt, INTERVAL duration_min MINUTE) <= win_end_dt

    UNION ALL

    SELECT employee_id,
           duration_min,
           DATE_ADD(slot_start_dt, INTERVAL 15 MINUTE),
           DATE_ADD(DATE_ADD(slot_start_dt, INTERVAL 15 MINUTE), INTERVAL duration_min MINUTE),
           win_end_dt
    FROM candidate_slots
    WHERE DATE_ADD(DATE_ADD(slot_start_dt, INTERVAL 15 MINUTE), INTERVAL duration_min MINUTE) <= win_end_dt
)
SELECT TIME(cs.slot_start_dt) AS available_start,
       TIME(cs.slot_end_dt)   AS available_end
FROM candidate_slots cs
WHERE cs.slot_start_dt > NOW()
  AND NOT EXISTS (
      SELECT 1
      FROM employee_time_off eto
      WHERE eto.employee_id = cs.employee_id
        AND @target_date BETWEEN eto.start_date AND eto.end_date
  )
  AND NOT EXISTS (
      SELECT 1
      FROM appointments a
      WHERE a.employee_id = cs.employee_id
        AND a.appointment_date = @target_date
        AND a.status = 'confirmed'
        AND a.start_time < TIME(cs.slot_end_dt)
        AND a.end_time   > TIME(cs.slot_start_dt)
  )
ORDER BY available_start;