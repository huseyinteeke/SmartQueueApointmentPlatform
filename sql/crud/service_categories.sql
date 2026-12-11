-- CRUD operations on service_categories (Efe Karan Hacımustafaoğlu)
-- Can be run in MySQL CLI or Workbench on the seeded database. Values are set with @ variables;
-- in Flask the same statements are sent with %s parameters.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick an existing business and its owner's user_id from the seeded data
SELECT b.business_id, o.user_id
INTO @business_id, @logged_in_owner
FROM businesses b
JOIN business_owners o ON o.owner_id = b.owner_id
ORDER BY b.business_id
LIMIT 1;

-- C: create a service category for the logged-in owner's business (FR-09)
-- UNIQUE (business_id, name) prevents duplicate category names within the same business.
INSERT INTO service_categories (business_id, name, description)
SELECT b.business_id,
       'Özel Bakım Paketleri',
       'Mevsimlik özel bakım ve kombine hizmetler'
FROM businesses b
JOIN business_owners o ON o.owner_id = b.owner_id
WHERE b.business_id = @business_id
  AND o.user_id = @logged_in_owner;

SET @category_id = LAST_INSERT_ID();

-- R: list all service categories of the business with their service counts (FR-09, FR-12)
SELECT sc.category_id,
       sc.name,
       sc.description,
       COUNT(s.service_id) AS service_count
FROM service_categories sc
LEFT JOIN services s ON s.category_id = sc.category_id
WHERE sc.business_id = @business_id
GROUP BY sc.category_id, sc.name, sc.description
ORDER BY sc.name;

-- R: read a single service category of the business (FR-09)
SELECT category_id, business_id, name, description
FROM service_categories
WHERE category_id = @category_id
  AND business_id = @business_id;

-- U: edit category name and description, only for a business of the logged-in owner (FR-09)
UPDATE service_categories sc
JOIN businesses b      ON b.business_id = sc.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
SET sc.name = 'VIP Bakım Paketleri',
    sc.description = 'Güncellenmiş özel bakım ve kombine hizmetler'
WHERE sc.category_id = @category_id
  AND o.user_id = @logged_in_owner;

-- Verify the update
SELECT category_id, business_id, name, description
FROM service_categories
WHERE category_id = @category_id;

-- D: delete a service category, only for a business of the logged-in owner (FR-09)
-- Any services in this category are kept with category_id = NULL (ON DELETE SET NULL).
DELETE sc
FROM service_categories sc
JOIN businesses b      ON b.business_id = sc.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
WHERE sc.category_id = @category_id
  AND o.user_id = @logged_in_owner;
