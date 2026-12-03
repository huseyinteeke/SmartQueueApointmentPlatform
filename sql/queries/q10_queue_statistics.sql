-- Q-10: Queue statistics and busiest hours for a business owner (FR-35), Kerem Kavun
-- Computes average waiting time (TIMESTAMPDIFF in minutes from joined_at to called_at) for served entries,
-- total served customers, and busiest hours grouped by HOUR(joined_at) ordered by count DESC.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick an owner and business that have seeded queue data
SELECT o.user_id, b.business_id
INTO @owner_user_id, @business_id
FROM business_owners o
JOIN businesses b ON b.owner_id = o.owner_id
WHERE EXISTS (SELECT 1 FROM queues q WHERE q.business_id = b.business_id)
ORDER BY b.business_id
LIMIT 1;

-- 1) Summary statistics per business of the owner
SELECT b.business_id,
       b.name                                                                           AS business_name,
       COUNT(DISTINCT q.queue_id)                                                       AS total_queues,
       COUNT(qe.entry_id)                                                               AS total_entries,
       SUM(qe.status = 'served')                                                        AS served_count,
       SUM(qe.status = 'no_show')                                                       AS no_show_count,
       SUM(qe.status = 'left')                                                          AS left_count,
       ROUND(AVG(CASE
                     WHEN qe.status = 'served' AND qe.called_at IS NOT NULL
                     THEN TIMESTAMPDIFF(MINUTE, qe.joined_at, qe.called_at)
                 END), 1)                                                               AS avg_wait_min,
       ROUND(AVG(CASE
                     WHEN qe.status = 'served' AND qe.called_at IS NOT NULL AND qe.served_at IS NOT NULL
                     THEN TIMESTAMPDIFF(MINUTE, qe.called_at, qe.served_at)
                 END), 1)                                                               AS avg_service_min_actual
FROM businesses b
JOIN business_owners o     ON o.owner_id = b.owner_id
JOIN queues q              ON q.business_id = b.business_id
LEFT JOIN queue_entries qe ON qe.queue_id = q.queue_id
WHERE o.user_id = @owner_user_id
  AND b.business_id = @business_id
GROUP BY b.business_id, b.name;

-- 2) Busiest hours for the business (ordered by entry volume DESC)
SELECT HOUR(qe.joined_at)                                                               AS arrival_hour,
       COUNT(qe.entry_id)                                                               AS total_arrivals,
       SUM(qe.status = 'served')                                                        AS served_count,
       ROUND(AVG(CASE
                     WHEN qe.status = 'served' AND qe.called_at IS NOT NULL
                     THEN TIMESTAMPDIFF(MINUTE, qe.joined_at, qe.called_at)
                 END), 1)                                                               AS avg_wait_min
FROM queues q
JOIN businesses b      ON b.business_id = q.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
JOIN queue_entries qe  ON qe.queue_id = q.queue_id
WHERE o.user_id = @owner_user_id
  AND b.business_id = @business_id
GROUP BY HOUR(qe.joined_at)
ORDER BY total_arrivals DESC, arrival_hour ASC;
