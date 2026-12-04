-- Q-11: Owner reply rate and average reply time per service (FR-27, FR-28), Yunus Kaan Öztürk
-- JOIN reviews, appointments, services, businesses and business_owners for one business,
-- GROUP BY service, calculate reply rate and AVG(TIMESTAMPDIFF(HOUR, created_at, replied_at)).

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick a business (and its owner's user_id) that has reviews in the seeded data
SELECT b.business_id, bo.user_id
INTO @business_id, @owner_user_id
FROM businesses b
JOIN business_owners bo ON bo.owner_id = b.owner_id
JOIN services s         ON s.business_id = b.business_id
JOIN appointments a     ON a.service_id = s.service_id
JOIN reviews r          ON r.appointment_id = a.appointment_id
GROUP BY b.business_id, bo.user_id
ORDER BY COUNT(r.review_id) DESC
LIMIT 1;

SELECT s.service_id,
       s.name AS service_name,
       COUNT(r.review_id) AS total_reviews,
       SUM(CASE WHEN r.owner_reply IS NOT NULL THEN 1 ELSE 0 END) AS replied_reviews,
       ROUND(
           SUM(CASE WHEN r.owner_reply IS NOT NULL THEN 1 ELSE 0 END) * 100.0 / COUNT(r.review_id),
           2
       ) AS reply_rate_pct,
       ROUND(
           AVG(TIMESTAMPDIFF(HOUR, r.created_at, r.replied_at)),
           2
       ) AS avg_reply_hours
FROM reviews r
JOIN appointments a     ON a.appointment_id = r.appointment_id
JOIN services s         ON s.service_id = a.service_id
JOIN businesses b       ON b.business_id = s.business_id
JOIN business_owners bo ON bo.owner_id = b.owner_id
WHERE b.business_id = @business_id
  AND bo.user_id    = @owner_user_id
GROUP BY s.service_id, s.name
ORDER BY reply_rate_pct ASC, total_reviews DESC;