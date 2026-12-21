-- Creates the project database and the application user.
-- Run once as the MySQL root user:
--   mysql -u root -p < sql/create_database.sql
-- The tables are created afterwards with sql/schema.sql.

CREATE DATABASE IF NOT EXISTS smartqueue
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_turkish_ci;

CREATE USER IF NOT EXISTS 'smartqueue_app'@'localhost' IDENTIFIED BY 'change-me';

GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX, REFERENCES
    ON smartqueue.* TO 'smartqueue_app'@'localhost';

FLUSH PRIVILEGES;
