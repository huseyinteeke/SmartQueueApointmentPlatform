-- CRUD operations on employee_services (Efe Karan Hacımustafaoğlu)
-- Can be run in MySQL CLI or Workbench on the seeded database. Values are set with @ variables;
-- in Flask the same statements are sent with %s parameters.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- Pick an active employee and active service from the same business that are not yet linked
SELECT b.business_id, o.user_id, e.employee_id, s.service_id
INTO @business_id, @logged_in_owner, @employee_id, @service_id
FROM employees e
JOIN services s        ON s.business_id = e.business_id
JOIN businesses b      ON b.business_id = e.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
WHERE e.is_active = TRUE
  AND s.is_active = TRUE
  AND NOT EXISTS (
      SELECT 1
      FROM employee_services es
      WHERE es.employee_id = e.employee_id
        AND es.service_id = s.service_id
  )
ORDER BY b.business_id, e.employee_id, s.service_id
LIMIT 1;

-- C: assign a service to an employee of the same business (FR-11)
-- Composite PRIMARY KEY (employee_id, service_id) rejects duplicate assignments.
-- Joining on s.business_id = e.business_id enforces the same-business rule alongside ownership.
INSERT INTO employee_services (employee_id, service_id)
SELECT e.employee_id, s.service_id
FROM employees e
JOIN services s        ON s.business_id = e.business_id
JOIN businesses b      ON b.business_id = e.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
WHERE e.employee_id = @employee_id
  AND s.service_id = @service_id
  AND o.user_id = @logged_in_owner;

-- R: list active employees who perform a given service with their average ratings (FR-11, FR-13)
SELECT e.employee_id,
       u.full_name,
       e.job_title,
       es.assigned_at,
       ROUND(AVG(r.rating), 2) AS avg_rating,
       COUNT(r.review_id)      AS review_count
FROM employee_services es
JOIN employees e        ON e.employee_id = es.employee_id
JOIN users u            ON u.user_id = e.user_id
LEFT JOIN appointments a ON a.employee_id = e.employee_id AND a.status = 'completed'
LEFT JOIN reviews r      ON r.appointment_id = a.appointment_id
WHERE es.service_id = @service_id
  AND e.is_active = TRUE
  AND u.is_active = TRUE
GROUP BY e.employee_id, u.full_name, e.job_title, es.assigned_at
ORDER BY u.full_name, e.employee_id;

-- R: list services assigned to a given employee (FR-11)
SELECT s.service_id,
       s.name         AS service_name,
       sc.name        AS category_name,
       s.duration_min,
       s.price,
       s.is_active,
       es.assigned_at
FROM employee_services es
JOIN services s                 ON s.service_id = es.service_id
LEFT JOIN service_categories sc ON sc.category_id = s.category_id
WHERE es.employee_id = @employee_id
ORDER BY s.name;

-- U: not applicable for a pure M:N junction table keyed by (employee_id, service_id);
-- changing an assignment is performed by deleting the old pair and inserting the new one.

-- D: remove an employee-service assignment, only for a business of the logged-in owner (FR-11)
DELETE es
FROM employee_services es
JOIN services s        ON s.service_id = es.service_id
JOIN businesses b      ON b.business_id = s.business_id
JOIN business_owners o ON o.owner_id = b.owner_id
WHERE es.employee_id = @employee_id
  AND es.service_id = @service_id
  AND o.user_id = @logged_in_owner;
