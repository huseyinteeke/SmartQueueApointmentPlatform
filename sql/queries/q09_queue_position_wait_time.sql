-- Q-09: Position and estimated waiting time in a queue (FR-31, NFR-15), Kerem Kavun
-- Correlated subquery counts waiting entries with a smaller ticket_no in the same queue,
-- and multiplies by avg_service_min to compute estimated waiting minutes for one customer.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick a waiting entry that has other waiting customers ahead of it in the seeded database
SELECT entry_id INTO @entry_id
FROM queue_entries
WHERE status = 'waiting'
ORDER BY ticket_no DESC, entry_id DESC
LIMIT 1;

SELECT e.entry_id,
       e.queue_id,
       b.name                                    AS business_name,
       COALESCE(s.name, 'All services')          AS service_name,
       e.ticket_no,
       e.status,
       e.joined_at,
       (SELECT COUNT(*)
        FROM queue_entries e2
        WHERE e2.queue_id = e.queue_id
          AND e2.status = 'waiting'
          AND e2.ticket_no < e.ticket_no)        AS people_ahead,
       (SELECT COUNT(*)
        FROM queue_entries e2
        WHERE e2.queue_id = e.queue_id
          AND e2.status = 'waiting'
          AND e2.ticket_no < e.ticket_no) + 1    AS queue_position,
       (SELECT COUNT(*)
        FROM queue_entries e2
        WHERE e2.queue_id = e.queue_id
          AND e2.status = 'waiting'
          AND e2.ticket_no < e.ticket_no)
           * q.avg_service_min                   AS estimated_wait_min
FROM queue_entries e
JOIN queues q        ON q.queue_id = e.queue_id
JOIN businesses b    ON b.business_id = q.business_id
LEFT JOIN services s ON s.service_id = q.service_id
WHERE e.entry_id = @entry_id;
