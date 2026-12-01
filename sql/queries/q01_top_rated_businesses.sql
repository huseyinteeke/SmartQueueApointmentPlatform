-- Q-01: Top-rated businesses in a city and category (FR-06), Hüseyin Teke
-- JOIN over four tables, AVG and COUNT, GROUP BY business, HAVING at least 5 reviews,
-- ordered by average rating. Needs the appointments and reviews seed data.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

SET @city = 'Ankara';
SET @category = 'hair_salon';

SELECT b.business_id,
       b.name,
       b.city,
       ROUND(AVG(r.rating), 2) AS avg_rating,
       COUNT(r.review_id)      AS review_count
FROM businesses b
JOIN services s     ON s.business_id = b.business_id
JOIN appointments a ON a.service_id = s.service_id
JOIN reviews r      ON r.appointment_id = a.appointment_id
WHERE b.is_active = TRUE
  AND b.city = @city
  AND b.category = @category
GROUP BY b.business_id, b.name, b.city
HAVING COUNT(r.review_id) >= 5
ORDER BY avg_rating DESC, review_count DESC;
