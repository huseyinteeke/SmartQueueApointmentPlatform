-- Q-08: Customers with many cancellations or no-shows in the last 3 months (FR-24, FR-25), Yunus Kaan Öztürk
-- JOIN appointments, users and services for one business, filter status IN ('cancelled', 'no_show')
-- in the last 3 months, GROUP BY customer, HAVING COUNT(*) >= 3, ORDER BY count DESC.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick a business that has at least one qualifying customer in the seeded data
SELECT s.business_id
INTO @business_id
FROM appointments a
JOIN services s ON s.service_id = a.service_id
WHERE a.status IN ('cancelled', 'no_show')
  AND a.appointment_date >= DATE_SUB(CURDATE(), INTERVAL 3 MONTH)
GROUP BY s.business_id, a.customer_id
HAVING COUNT(*) >= 3
ORDER BY COUNT(*) DESC
LIMIT 1;

SELECT u.user_id,
       u.full_name,
       u.email,
       COUNT(*) AS total_missed_or_cancelled,
       SUM(CASE WHEN a.status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_count,
       SUM(CASE WHEN a.status = 'no_show'   THEN 1 ELSE 0 END) AS no_show_count
FROM appointments a
JOIN users u    ON u.user_id = a.customer_id
JOIN services s ON s.service_id = a.service_id
WHERE s.business_id = @business_id
  AND a.status IN ('cancelled', 'no_show')
  AND a.appointment_date >= DATE_SUB(CURDATE(), INTERVAL 3 MONTH)
GROUP BY u.user_id, u.full_name, u.email
HAVING COUNT(*) >= 3
ORDER BY total_missed_or_cancelled DESC, u.full_name;