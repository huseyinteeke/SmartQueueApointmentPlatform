-- CRUD operations on businesses and business_hours (Hüseyin Teke)
-- Uses the first owner of the seeded data as the logged-in owner.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

SELECT user_id INTO @logged_in_user FROM business_owners ORDER BY owner_id LIMIT 1;

-- C: create a business with its 7 weekly opening hours in one transaction (FR-04, FR-05)
START TRANSACTION;
INSERT INTO businesses (owner_id, name, category, city, address, phone, description)
SELECT owner_id, 'Berber Ali', 'barber', 'Ankara', 'Atatürk Caddesi No: 10, Çankaya, Ankara', '0312 555 66 77',
       'Saç ve sakal kesimi'
FROM business_owners
WHERE user_id = @logged_in_user;
SET @business_id = LAST_INSERT_ID();

INSERT INTO business_hours (business_id, day_of_week, open_time, close_time, is_closed) VALUES
    (@business_id, 0, '09:00', '20:00', FALSE),
    (@business_id, 1, '09:00', '20:00', FALSE),
    (@business_id, 2, '09:00', '20:00', FALSE),
    (@business_id, 3, '09:00', '20:00', FALSE),
    (@business_id, 4, '09:00', '20:00', FALSE),
    (@business_id, 5, '10:00', '18:00', FALSE),
    (@business_id, 6, NULL, NULL, TRUE);
COMMIT;

-- R: search active businesses by city and category (FR-06)
SELECT business_id, name, category, city, address, phone
FROM businesses
WHERE is_active = TRUE AND city = 'Ankara' AND category = 'barber'
ORDER BY name;

-- R: search active businesses by name (FR-06)
SELECT business_id, name, category, city, address, phone
FROM businesses
WHERE is_active = TRUE AND name LIKE '%Berber%'
ORDER BY city, name;

-- R: average rating shown on the business page (FR-06)
SELECT ROUND(AVG(r.rating), 2) AS avg_rating, COUNT(r.review_id) AS review_count
FROM reviews r
JOIN appointments a ON a.appointment_id = r.appointment_id
JOIN services s     ON s.service_id = a.service_id
WHERE s.business_id = @business_id;

-- R: business page with its opening hours (FR-05, FR-06)
SELECT b.name, h.day_of_week, h.open_time, h.close_time, h.is_closed
FROM businesses b
JOIN business_hours h ON h.business_id = b.business_id
WHERE b.business_id = @business_id
ORDER BY h.day_of_week;

-- U: edit details, only for a business of the logged-in owner (FR-04)
UPDATE businesses b
JOIN business_owners o ON o.owner_id = b.owner_id
SET b.phone = '0312 555 00 11', b.description = 'Saç, sakal ve cilt bakımı'
WHERE b.business_id = @business_id AND o.user_id = @logged_in_user;

-- U: change the opening hours of one day (FR-05)
UPDATE business_hours h
JOIN businesses b ON b.business_id = h.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
SET h.open_time = '10:00', h.close_time = '16:00', h.is_closed = FALSE
WHERE h.business_id = @business_id AND h.day_of_week = 6 AND o.user_id = @logged_in_user;

-- U: the admin deactivates and reactivates a business (FR-07)
UPDATE businesses SET is_active = FALSE WHERE business_id = @business_id;
UPDATE businesses SET is_active = TRUE  WHERE business_id = @business_id;

-- D: delete only when there is no appointment or queue history, otherwise deactivate (FR-04, FR-07).
-- business_hours, categories and services are removed with ON DELETE CASCADE.
SELECT EXISTS (SELECT 1 FROM appointments a JOIN services s ON s.service_id = a.service_id
               WHERE s.business_id = @business_id)
    OR EXISTS (SELECT 1 FROM queues q WHERE q.business_id = @business_id)
INTO @has_history;

DELETE FROM businesses WHERE business_id = @business_id AND @has_history = 0;
UPDATE businesses SET is_active = FALSE WHERE business_id = @business_id AND @has_history = 1;
