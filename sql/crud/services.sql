-- CRUD operations on services (Efe Karan Hacımustafaoğlu)
-- Can be run in MySQL CLI or Workbench on the seeded database. Values are set with @ variables;
-- in Flask the same statements are sent with %s parameters.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick an existing business, its owner's user_id, and one of its categories
SELECT b.business_id, o.user_id
INTO @business_id, @logged_in_owner
FROM businesses b
JOIN business_owners o ON o.owner_id = b.owner_id
ORDER BY b.business_id
LIMIT 1;

SELECT category_id
INTO @category_id
FROM service_categories
WHERE business_id = @business_id
ORDER BY category_id
LIMIT 1;

-- C: create a new service for the logged-in owner's business (FR-08)
-- Verifies both business ownership and that category_id (when provided) belongs to the same business.
-- CHECK (duration_min > 0), CHECK (price >= 0) and UNIQUE (business_id, name) are enforced by the schema.
INSERT INTO services (business_id, category_id, name, description, duration_min, price)
SELECT b.business_id,
       @category_id,
       'Özel Bakım Seansı',
       'Detaylı bakım hizmeti',
       45,
       350.00
FROM businesses b
JOIN business_owners o ON o.owner_id = b.owner_id
WHERE b.business_id = @business_id
  AND o.user_id = @logged_in_owner
  AND (@category_id IS NULL OR EXISTS (
      SELECT 1
      FROM service_categories sc
      WHERE sc.category_id = @category_id
        AND sc.business_id = b.business_id
  ));

SET @service_id = LAST_INSERT_ID();

-- R: list active services of a business filtered by category, price and duration, sorted by price (FR-12)
SET @filter_category_id = @category_id;
SET @max_price = 1000.00;
SET @max_duration = 90;

SELECT s.service_id,
       s.name,
       sc.name AS category_name,
       s.duration_min,
       s.price,
       s.is_active
FROM services s
LEFT JOIN service_categories sc ON sc.category_id = s.category_id
WHERE s.business_id = @business_id
  AND s.is_active = TRUE
  AND (@filter_category_id IS NULL OR s.category_id = @filter_category_id)
  AND (@max_price IS NULL OR s.price <= @max_price)
  AND (@max_duration IS NULL OR s.duration_min <= @max_duration)
ORDER BY s.price ASC, s.duration_min ASC;

-- R: service detail with category name, average rating and review count (FR-13)
-- Filtering completed appointments in the LEFT JOIN ON clause keeps services with zero reviews.
SELECT s.service_id,
       s.name,
       s.description,
       sc.name                    AS category_name,
       s.duration_min,
       s.price,
       s.is_active,
       ROUND(AVG(r.rating), 2)    AS avg_rating,
       COUNT(r.review_id)         AS review_count
FROM services s
LEFT JOIN service_categories sc ON sc.category_id = s.category_id
LEFT JOIN appointments a        ON a.service_id = s.service_id AND a.status = 'completed'
LEFT JOIN reviews r             ON r.appointment_id = a.appointment_id
WHERE s.service_id = @service_id
GROUP BY s.service_id, s.name, s.description, sc.name, s.duration_min, s.price, s.is_active;

-- U: edit service details, only for a business of the logged-in owner (FR-08)
UPDATE services s
JOIN businesses b      ON b.business_id = s.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
SET s.category_id  = @category_id,
    s.name         = 'Özel Bakım Seansı (Genişletilmiş)',
    s.description  = 'Güncellenmiş detaylı bakım hizmeti',
    s.duration_min = 60,
    s.price        = 420.00
WHERE s.service_id = @service_id
  AND o.user_id = @logged_in_owner
  AND (@category_id IS NULL OR EXISTS (
      SELECT 1
      FROM service_categories sc
      WHERE sc.category_id = @category_id
        AND sc.business_id = b.business_id
  ));

-- U: temporarily deactivate and re-activate a service (FR-10)
-- Inactive services are excluded from new bookings.
UPDATE services s
JOIN businesses b      ON b.business_id = s.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
SET s.is_active = FALSE
WHERE s.service_id = @service_id
  AND o.user_id = @logged_in_owner;

UPDATE services s
JOIN businesses b      ON b.business_id = s.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
SET s.is_active = TRUE
WHERE s.service_id = @service_id
  AND o.user_id = @logged_in_owner;

-- D: delete a service ONLY if it was never booked; otherwise deactivate it so history/reports stay intact (FR-08, FR-10)
SELECT EXISTS (
    SELECT 1 FROM appointments WHERE service_id = @service_id
) INTO @has_appointments;

DELETE s
FROM services s
JOIN businesses b      ON b.business_id = s.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
WHERE s.service_id = @service_id
  AND o.user_id = @logged_in_owner
  AND @has_appointments = 0;

UPDATE services s
JOIN businesses b      ON b.business_id = s.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
SET s.is_active = FALSE
WHERE s.service_id = @service_id
  AND o.user_id = @logged_in_owner
  AND @has_appointments = 1;
