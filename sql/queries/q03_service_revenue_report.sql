-- Q-03: Bookings and revenue per service in a date range (FR-14), Efe Karan Hacımustafaoğlu
-- LEFT JOIN keeps services with zero completed bookings in the selected period.
-- Uses appointments.booked_price so revenue stays accurate even if services.price changed later.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick a business that has seeded appointments and its owner's user_id
SELECT b.business_id, o.user_id
INTO @business_id, @owner_user_id
FROM businesses b
JOIN business_owners o ON o.owner_id = b.owner_id
WHERE EXISTS (
    SELECT 1
    FROM services s
    JOIN appointments a ON a.service_id = s.service_id
    WHERE s.business_id = b.business_id
)
ORDER BY b.business_id
LIMIT 1;

SET @start_date = CURRENT_DATE - INTERVAL 180 DAY;
SET @end_date   = CURRENT_DATE;

SELECT s.service_id,
       s.name                              AS service_name,
       sc.name                             AS category_name,
       s.price                             AS current_price,
       s.is_active,
       COUNT(a.appointment_id)             AS completed_bookings,
       COALESCE(SUM(a.booked_price), 0.00) AS total_revenue
FROM services s
JOIN businesses b               ON b.business_id = s.business_id
JOIN business_owners o          ON o.owner_id = b.owner_id
LEFT JOIN service_categories sc ON sc.category_id = s.category_id
LEFT JOIN appointments a        ON a.service_id = s.service_id
                               AND a.status = 'completed'
                               AND a.appointment_date BETWEEN @start_date AND @end_date
WHERE b.business_id = @business_id
  AND o.user_id = @owner_user_id
GROUP BY s.service_id, s.name, sc.name, s.price, s.is_active
ORDER BY total_revenue DESC, completed_bookings DESC, s.name ASC;
