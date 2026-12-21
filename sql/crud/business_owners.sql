-- CRUD operations on business_owners (Hüseyin Teke)

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- C: an owner account is created together with its profile in one transaction (FR-01, FR-04)
START TRANSACTION;
INSERT INTO users (full_name, email, password_hash, phone, role)
VALUES ('Mehmet Kaya', 'new.owner@beebooking.test', 'scrypt:placeholder-hash', '0533 222 33 44', 'owner');
SET @user_id = LAST_INSERT_ID();
INSERT INTO business_owners (user_id, company_title, tax_number)
VALUES (@user_id, 'Kaya Kuaförlük Ltd. Şti.', '1234567890');
SET @owner_id = LAST_INSERT_ID();
COMMIT;

-- R: owners waiting for verification, shown to the admin (FR-07)
SELECT o.owner_id, u.full_name, u.email, o.company_title, o.tax_number, o.created_at
FROM business_owners o
JOIN users u ON u.user_id = o.user_id
WHERE o.is_verified = FALSE
ORDER BY o.created_at;

-- U: the owner edits the owner profile; uq_business_owners_tax rejects a tax number of another owner (FR-04)
UPDATE business_owners
SET company_title = 'Kaya Güzellik Ltd. Şti.', tax_number = '1234567891'
WHERE owner_id = @owner_id;

-- U: the admin verifies the owner (FR-07)
UPDATE business_owners
SET is_verified = TRUE, verified_at = NOW()
WHERE owner_id = @owner_id;

-- D: owner profiles are not deleted (ON DELETE RESTRICT from businesses);
-- the account is deactivated with the soft delete in users.sql instead.
