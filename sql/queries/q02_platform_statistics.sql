-- Q-02: Platform statistics for the admin (FR-07), Hüseyin Teke

-- @ variables must use the same collation as the tables
SET NAMES utf8mb4 COLLATE utf8mb4_turkish_ci;

-- 1) One summary row built from scalar subqueries
SELECT (SELECT COUNT(*) FROM users)                                    AS total_users,
       (SELECT COUNT(*) FROM users WHERE is_active = TRUE)             AS active_users,
       (SELECT COUNT(*) FROM business_owners WHERE is_verified = TRUE) AS verified_owners,
       (SELECT COUNT(*) FROM business_owners WHERE is_verified = FALSE) AS pending_owners,
       (SELECT COUNT(*) FROM businesses WHERE is_active = TRUE)        AS active_businesses,
       (SELECT COUNT(*) FROM appointments)                             AS total_appointments;

-- 2) Users per role
SELECT role,
       COUNT(*)                    AS users,
       SUM(is_active = TRUE)       AS active
FROM users
GROUP BY role
ORDER BY users DESC;

-- 3) Appointments per month and status (needs the appointments seed data)
SELECT DATE_FORMAT(appointment_date, '%Y-%m') AS month,
       COUNT(*)                                AS appointments,
       SUM(status = 'completed')               AS completed,
       SUM(status = 'cancelled')               AS cancelled,
       SUM(status = 'no_show')                 AS no_show
FROM appointments
GROUP BY DATE_FORMAT(appointment_date, '%Y-%m')
ORDER BY month;
