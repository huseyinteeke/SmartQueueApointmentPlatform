-- FR-16: A business owner updates an employee's job title.
USE smartqueue;

-- In this demo, select an employee and the user ID of their business owner.
SET @employee_id = NULL;
SET @owner_user_id = NULL;

SELECT e.employee_id, o.user_id
INTO @employee_id, @owner_user_id
FROM employees AS e
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
WHERE e.is_active = TRUE
  AND e.job_title <> 'Senior Technician'
ORDER BY e.employee_id
LIMIT 1;

START TRANSACTION;

-- 1. See the original title.
SELECT employee_id, job_title AS title_before
FROM employees
WHERE employee_id = @employee_id;

-- 2. Update the title only if the employee belongs to this owner.
UPDATE employees AS e
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
SET e.job_title = 'Senior Technician'
WHERE e.employee_id = @employee_id
  AND o.user_id = @owner_user_id;

SELECT ROW_COUNT() AS rows_updated;

-- 3. See the new title.
SELECT employee_id, job_title AS title_after
FROM employees
WHERE employee_id = @employee_id;

-- Restore the original title so the demo can be repeated.
ROLLBACK;
-- FR-15: A business owner creates an employee account and staff record.
SET @business_id = NULL;
SET @owner_user_id = NULL;

-- Pick a business and its owner for the demo.
SELECT b.business_id, o.user_id
INTO @business_id, @owner_user_id
FROM businesses AS b
JOIN business_owners AS o ON o.owner_id = b.owner_id
WHERE b.is_active = TRUE
ORDER BY b.business_id
LIMIT 1;

-- Set this to a Werkzeug password hash when preparing the demo.
SET @password_hash = NULL;
SET @email = CONCAT('demo.employee.', UUID(), '@example.com');

START TRANSACTION;

-- 1. Create the login account for a business owned by the acting user.
INSERT INTO users (full_name, email, password_hash, role)
SELECT 'Demo Employee', @email, @password_hash, 'employee'
FROM businesses AS b
JOIN business_owners AS o ON o.owner_id = b.owner_id
WHERE b.business_id = @business_id
  AND o.user_id = @owner_user_id
  AND b.is_active = TRUE
  AND @password_hash IS NOT NULL;

SET @user_created = ROW_COUNT();
SET @new_user_id = IF(@user_created = 1, LAST_INSERT_ID(), NULL);

-- 2. Link the new login to the business.
INSERT INTO employees (user_id, business_id, job_title, hire_date)
SELECT @new_user_id, b.business_id, 'Technician', CURRENT_DATE
FROM businesses AS b
JOIN business_owners AS o ON o.owner_id = b.owner_id
WHERE b.business_id = @business_id
  AND o.user_id = @owner_user_id
  AND @new_user_id IS NOT NULL;

SELECT ROW_COUNT() AS employees_created;

SELECT u.user_id, u.full_name, u.role, e.employee_id, e.job_title, b.name AS business_name
FROM users AS u
JOIN employees AS e ON e.user_id = u.user_id
JOIN businesses AS b ON b.business_id = e.business_id
WHERE u.user_id = @new_user_id;

ROLLBACK;

-- FR-16: A business owner deactivates, reactivates or removes an employee.
SET @employee_id = NULL;
SET @owner_user_id = NULL;

-- Pick an active employee for the demo.
SELECT e.employee_id, o.user_id
INTO @employee_id, @owner_user_id
FROM employees AS e
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
WHERE e.is_active = TRUE
ORDER BY e.employee_id
LIMIT 1;

START TRANSACTION;

-- Lock the employee row while checking appointments and changing status.
SELECT employee_id
FROM employees
WHERE employee_id = @employee_id
FOR UPDATE;

-- Deactivate only when there are no upcoming confirmed appointments.
UPDATE employees AS e
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
SET e.is_active = FALSE
WHERE e.employee_id = @employee_id
  AND o.user_id = @owner_user_id
  AND e.is_active = TRUE
  AND NOT EXISTS (
      SELECT 1
      FROM appointments AS a
      WHERE a.employee_id = e.employee_id
        AND a.status = 'confirmed'
        AND TIMESTAMP(a.appointment_date, a.start_time) >= CURRENT_TIMESTAMP
  );

SELECT ROW_COUNT() AS employees_deactivated;

SELECT employee_id, job_title, is_active
FROM employees
WHERE employee_id = @employee_id;

-- Reactivate the employee.
UPDATE employees AS e
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
SET e.is_active = TRUE
WHERE e.employee_id = @employee_id
  AND o.user_id = @owner_user_id;

-- Remove the staff record only when it has no appointment history.
DELETE e
FROM employees AS e
JOIN businesses AS b ON b.business_id = e.business_id
JOIN business_owners AS o ON o.owner_id = b.owner_id
WHERE e.employee_id = @employee_id
  AND o.user_id = @owner_user_id
  AND NOT EXISTS (
      SELECT 1
      FROM appointments AS a
      WHERE a.employee_id = e.employee_id
  );

SELECT ROW_COUNT() AS employees_removed;

ROLLBACK;
