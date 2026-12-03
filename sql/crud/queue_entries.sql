-- CRUD operations on queue_entries (Kerem Kavun)
-- Can be run in MySQL Workbench on the seeded database. Values are set with @ variables;
-- in Flask the same statements are sent with %s parameters.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick an open queue, an active customer, and an active employee of the same business
SELECT queue_id, business_id INTO @queue_id, @business_id
FROM queues
WHERE status = 'open'
ORDER BY queue_date DESC, queue_id DESC
LIMIT 1;

SELECT user_id INTO @customer_id
FROM users
WHERE role = 'customer' AND is_active = TRUE
ORDER BY user_id
LIMIT 1;

SELECT employee_id INTO @employee_id
FROM employees
WHERE business_id = @business_id AND is_active = TRUE
ORDER BY employee_id
LIMIT 1;

-- C: customer joins an open queue inside a transaction (FR-30, NFR-13)
-- Locks the queue row (SELECT ... FOR UPDATE), checks open status and capacity,
-- and assigns ticket_no = MAX(ticket_no) + 1 so concurrent joins never collide.
START TRANSACTION;
SELECT status, max_capacity INTO @q_status, @q_capacity
FROM queues
WHERE queue_id = @queue_id
FOR UPDATE;

SELECT COUNT(*), COALESCE(MAX(ticket_no), 0) + 1
INTO @current_count, @next_ticket
FROM queue_entries
WHERE queue_id = @queue_id;

INSERT INTO queue_entries (queue_id, customer_id, ticket_no, status)
SELECT @queue_id, @customer_id, @next_ticket, 'waiting'
WHERE @q_status = 'open'
  AND @current_count < @q_capacity;
SET @entry_id = LAST_INSERT_ID();
COMMIT;

-- R: public queue display - ticket currently being served and number of waiting entries (FR-34)
SELECT q.queue_id,
       b.name                                                    AS business_name,
       COALESCE(s.name, 'All services')                          AS service_name,
       q.status                                                  AS queue_status,
       MAX(CASE WHEN qe.status = 'called' THEN qe.ticket_no END) AS serving_ticket,
       COALESCE(SUM(qe.status = 'waiting'), 0)                   AS waiting_count,
       q.max_capacity,
       q.avg_service_min
FROM queues q
JOIN businesses b          ON b.business_id = q.business_id
LEFT JOIN services s       ON s.service_id = q.service_id
LEFT JOIN queue_entries qe ON qe.queue_id = q.queue_id
WHERE q.queue_id = @queue_id
GROUP BY q.queue_id, b.name, s.name, q.status, q.max_capacity, q.avg_service_min;

-- R: view the customer's own ticket details
SELECT qe.entry_id, qe.queue_id, qe.ticket_no, qe.status, qe.joined_at, u.full_name AS customer_name
FROM queue_entries qe
JOIN users u ON u.user_id = qe.customer_id
WHERE qe.entry_id = @entry_id;

-- U (1): customer leaves the queue before being called (FR-32)
-- Insert a second temporary entry to demonstrate customer leaving while still 'waiting'
START TRANSACTION;
SELECT COALESCE(MAX(ticket_no), 0) + 1 INTO @leave_ticket
FROM queue_entries
WHERE queue_id = @queue_id
FOR UPDATE;
INSERT INTO queue_entries (queue_id, customer_id, ticket_no, status)
VALUES (@queue_id, @customer_id, @leave_ticket, 'waiting');
SET @leave_entry_id = LAST_INSERT_ID();
COMMIT;

UPDATE queue_entries
SET status = 'left'
WHERE entry_id = @leave_entry_id
  AND customer_id = @customer_id
  AND status = 'waiting';

-- U (2): employee calls the next waiting customer (lowest ticket_no) (FR-33)
START TRANSACTION;
SELECT entry_id INTO @next_entry_id
FROM queue_entries
WHERE queue_id = @queue_id AND status = 'waiting'
ORDER BY ticket_no ASC
LIMIT 1
FOR UPDATE;

UPDATE queue_entries
SET status    = 'called',
    called_at = NOW(),
    served_by = @employee_id
WHERE entry_id = @next_entry_id;
COMMIT;

-- U (3): employee marks the called customer as served (or 'no_show') (FR-33)
UPDATE queue_entries
SET status    = 'served',
    served_at = NOW()
WHERE entry_id = @next_entry_id
  AND status = 'called';

-- D: In normal operation, queue entries are kept for statistics (FR-35); customers leave via
-- status = 'left', and queues with entries are closed instead of deleted (deleting a queue
-- removes its entries via ON DELETE CASCADE). Here we clean up only the temporary test rows
-- created above if they are still unused.
DELETE FROM queue_entries WHERE entry_id IN (@entry_id, @leave_entry_id);
