-- CRUD operations on queues (Kerem Kavun)
-- Can be run in MySQL Workbench on the seeded database. Values are set with @ variables;
-- in Flask the same statements are sent with %s parameters.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick an existing business that has queues and its owner user_id
SELECT b.business_id, o.user_id
INTO @business_id, @logged_in_owner
FROM businesses b
JOIN business_owners o ON o.owner_id = b.owner_id
WHERE EXISTS (SELECT 1 FROM queues q WHERE q.business_id = b.business_id)
ORDER BY b.business_id
LIMIT 1;

-- Pick one active service of that business (optional FK on queues)
SELECT service_id INTO @service_id
FROM services
WHERE business_id = @business_id AND is_active = TRUE
ORDER BY service_id
LIMIT 1;

-- C: create a daily queue for the business, optionally for one service (FR-29)
INSERT INTO queues (business_id, service_id, queue_date, max_capacity, status, avg_service_min)
SELECT b.business_id, @service_id, CURDATE(), 30, 'open', 20
FROM businesses b
JOIN business_owners o ON o.owner_id = b.owner_id
WHERE b.business_id = @business_id
  AND o.user_id = @logged_in_owner;
SET @queue_id = LAST_INSERT_ID();

-- R: list daily queues of a business with service name, waiting count and currently called ticket (FR-29, FR-34)
SELECT q.queue_id,
       q.queue_date,
       COALESCE(s.name, 'All services')                       AS service_name,
       q.status,
       q.max_capacity,
       q.avg_service_min,
       COUNT(qe.entry_id)                                     AS total_entries,
       COALESCE(SUM(qe.status = 'waiting'), 0)                AS waiting_count,
       MAX(CASE WHEN qe.status = 'called' THEN qe.ticket_no END) AS current_ticket
FROM queues q
LEFT JOIN services s       ON s.service_id = q.service_id
LEFT JOIN queue_entries qe ON qe.queue_id = q.queue_id
WHERE q.business_id = @business_id
GROUP BY q.queue_id, q.queue_date, s.name, q.status, q.max_capacity, q.avg_service_min
ORDER BY q.queue_date DESC, q.queue_id DESC;

-- U: update capacity, average service time, or open/close status (FR-29, owner check via business_owners)
UPDATE queues q
JOIN businesses b      ON b.business_id = q.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
SET q.max_capacity = 35,
    q.avg_service_min = 15,
    q.status = 'closed'
WHERE q.queue_id = @queue_id
  AND o.user_id = @logged_in_owner;

-- Re-open the queue
UPDATE queues q
JOIN businesses b      ON b.business_id = q.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
SET q.status = 'open'
WHERE q.queue_id = @queue_id
  AND o.user_id = @logged_in_owner;

-- D: delete a queue ONLY when it has no entries; otherwise close it so history stays available for stats (FR-29)
SELECT EXISTS (SELECT 1 FROM queue_entries WHERE queue_id = @queue_id) INTO @has_entries;

DELETE q
FROM queues q
JOIN businesses b      ON b.business_id = q.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
WHERE q.queue_id = @queue_id
  AND o.user_id = @logged_in_owner
  AND @has_entries = 0;

UPDATE queues q
JOIN businesses b      ON b.business_id = q.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
SET q.status = 'closed'
WHERE q.queue_id = @queue_id
  AND o.user_id = @logged_in_owner
  AND @has_entries = 1;
