-- Q-04: Active services not booked in the last 30 days (FR-10, FR-14), Efe Karan Hacımustafaoğlu
-- Uses a correlated NOT EXISTS subquery on appointments with a 30-day date filter
-- to highlight idle services the owner may want to update or deactivate.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick an existing business and its owner's user_id
SELECT b.business_id, o.user_id
INTO @business_id, @owner_user_id
FROM businesses b
JOIN business_owners o ON o.owner_id = b.owner_id
ORDER BY b.business_id
LIMIT 1;

SELECT s.service_id,
       s.name         AS service_name,
       sc.name        AS category_name,
       s.duration_min,
       s.price,
       (
           SELECT MAX(a2.appointment_date)
           FROM appointments a2
           WHERE a2.service_id = s.service_id
             AND a2.status <> 'cancelled'
       )              AS last_booked_date
FROM services s
JOIN businesses b               ON b.business_id = s.business_id
JOIN business_owners o          ON o.owner_id = b.owner_id
LEFT JOIN service_categories sc ON sc.category_id = s.category_id
WHERE b.business_id = @business_id
  AND o.user_id = @owner_user_id
  AND s.is_active = TRUE
  AND NOT EXISTS (
      SELECT 1
      FROM appointments a
      WHERE a.service_id = s.service_id
        AND a.appointment_date >= CURRENT_DATE - INTERVAL 30 DAY
        AND a.status <> 'cancelled'
  )
ORDER BY last_booked_date ASC, s.name ASC;
