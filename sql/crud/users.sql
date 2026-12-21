-- CRUD operations on users (Hüseyin Teke)
-- Can be run in MySQL Workbench on the seeded database. Values are set with @ variables;
-- in Flask the same statements are sent with %s parameters.

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- C: register a new customer (FR-01). The password hash is created in Python (werkzeug).
SET @email = 'new.customer@beebooking.test';
INSERT INTO users (full_name, email, password_hash, phone, role)
VALUES ('Ayşe Yılmaz', @email, 'scrypt:placeholder-hash', '0532 111 22 33', 'customer');
SET @user_id = LAST_INSERT_ID();

-- R: login lookup (FR-02). The application compares the password hash and checks is_active.
SELECT user_id, full_name, password_hash, role, is_active
FROM users
WHERE email = @email;

-- U: update profile (FR-03)
UPDATE users
SET full_name = 'Ayşe Yılmaz Demir', phone = '0532 444 55 66'
WHERE user_id = @user_id;

-- U: change password (FR-03). The application first checks the current password against the stored hash.
UPDATE users
SET password_hash = 'scrypt:new-placeholder-hash'
WHERE user_id = @user_id;

-- R: the admin searches users by name or e-mail with role and status filters (FR-07)
SELECT user_id, full_name, email, phone, role, is_active, created_at
FROM users
WHERE (full_name LIKE '%Demir%' OR email LIKE '%Demir%')
  AND role = 'customer'
  AND is_active = TRUE
ORDER BY role, full_name, user_id
LIMIT 200;

-- D: delete own account (FR-03) is a soft delete, the row is kept for appointment and queue history
UPDATE users
SET full_name = 'Deleted user',
    email     = CONCAT('deleted_', user_id, '@example.invalid'),
    phone     = NULL,
    is_active = FALSE
WHERE user_id = @user_id;

SELECT user_id, full_name, email, phone, is_active FROM users WHERE user_id = @user_id;
