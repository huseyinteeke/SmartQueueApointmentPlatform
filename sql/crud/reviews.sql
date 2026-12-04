-- CRUD operations on reviews (Yunus Kaan Öztürk)
-- Covers FR-06, FR-13, FR-27, FR-28 and NFR-11.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick a completed appointment that does not have a review yet
SELECT a.appointment_id, a.customer_id, b.business_id, bo.user_id
INTO @appointment_id, @customer_id, @business_id, @owner_user_id
FROM appointments a
JOIN services s         ON s.service_id = a.service_id
JOIN businesses b       ON b.business_id = s.business_id
JOIN business_owners bo ON bo.owner_id = b.owner_id
LEFT JOIN reviews r     ON r.appointment_id = a.appointment_id
WHERE a.status = 'completed'
  AND r.review_id IS NULL
ORDER BY a.appointment_id
LIMIT 1;


-- C: customer writes a review for their own completed appointment (FR-27, NFR-11)
-- UNIQUE(appointment_id) prevents writing a second review for the same appointment.
INSERT INTO reviews (appointment_id, rating, comment)
SELECT a.appointment_id, 5, 'Tam saatinde hizmet aldım, çok memnun kaldım.'
FROM appointments a
WHERE a.appointment_id = @appointment_id
  AND a.customer_id = @customer_id
  AND a.status = 'completed';

SET @review_id = LAST_INSERT_ID();


-- R: read reviews of a business with customer name, service name and owner reply (FR-06, FR-13, FR-28)
SELECT r.review_id,
       s.name           AS service_name,
       u_cust.full_name AS customer_name,
       r.rating,
       r.comment,
       r.owner_reply,
       r.replied_at,
       r.created_at
FROM reviews r
JOIN appointments a ON a.appointment_id = r.appointment_id
JOIN services s     ON s.service_id = a.service_id
JOIN users u_cust   ON u_cust.user_id = a.customer_id
WHERE s.business_id = @business_id
ORDER BY r.created_at DESC
LIMIT 20;


-- U: customer edits their own review (FR-27)
UPDATE reviews r
JOIN appointments a ON a.appointment_id = r.appointment_id
SET r.rating  = 4,
    r.comment = 'Hizmet çok iyiydi, sadece biraz bekleme oldu.'
WHERE r.review_id = @review_id
  AND a.customer_id = @customer_id;


-- U: business owner writes a reply to a review of their own business (FR-28)
UPDATE reviews r
JOIN appointments a     ON a.appointment_id = r.appointment_id
JOIN services s         ON s.service_id = a.service_id
JOIN businesses b       ON b.business_id = s.business_id
JOIN business_owners bo ON bo.owner_id = b.owner_id
SET r.owner_reply = 'Geri bildiriminiz için teşekkür ederiz, bekleme süresini iyileştireceğiz.',
    r.replied_at  = NOW()
WHERE r.review_id = @review_id
  AND bo.user_id = @owner_user_id;


-- U: business owner removes their reply (sets both columns back to NULL) (FR-28)
UPDATE reviews r
JOIN appointments a     ON a.appointment_id = r.appointment_id
JOIN services s         ON s.service_id = a.service_id
JOIN businesses b       ON b.business_id = s.business_id
JOIN business_owners bo ON bo.owner_id = b.owner_id
SET r.owner_reply = NULL,
    r.replied_at  = NULL
WHERE r.review_id = @review_id
  AND bo.user_id = @owner_user_id;


-- D: customer deletes their own review (FR-27)
DELETE r
FROM reviews r
JOIN appointments a ON a.appointment_id = r.appointment_id
WHERE r.review_id = @review_id
  AND a.customer_id = @customer_id;