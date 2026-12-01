-- BeeBooking (Smart Queue & Appointment Platform) - database schema
-- Follows the 14 tables of the Milestone 2 data model document (Section 6).
-- Run after sql/create_database.sql:
--   mysql -u smartqueue_app -p smartqueue < sql/schema.sql
-- Re-running the file drops and recreates all tables (all data is lost).

SET NAMES utf8mb4;

DROP TABLE IF EXISTS queue_entries;
DROP TABLE IF EXISTS queues;
DROP TABLE IF EXISTS reviews;
DROP TABLE IF EXISTS appointments;
DROP TABLE IF EXISTS employee_time_off;
DROP TABLE IF EXISTS employee_schedules;
DROP TABLE IF EXISTS employee_services;
DROP TABLE IF EXISTS employees;
DROP TABLE IF EXISTS services;
DROP TABLE IF EXISTS service_categories;
DROP TABLE IF EXISTS business_hours;
DROP TABLE IF EXISTS businesses;
DROP TABLE IF EXISTS business_owners;
DROP TABLE IF EXISTS users;


-- Table 1: users
CREATE TABLE users (
    user_id        INT          NOT NULL AUTO_INCREMENT,
    full_name      VARCHAR(100) NOT NULL,
    email          VARCHAR(120) NOT NULL,
    password_hash  VARCHAR(255) NOT NULL,
    phone          VARCHAR(20)  NULL,
    role           ENUM('admin', 'owner', 'employee', 'customer') NOT NULL DEFAULT 'customer',
    is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id),
    UNIQUE KEY uq_users_email (email)
) ENGINE = InnoDB;


-- Table 2: business_owners
CREATE TABLE business_owners (
    owner_id       INT          NOT NULL AUTO_INCREMENT,
    user_id        INT          NOT NULL,
    company_title  VARCHAR(150) NULL,
    tax_number     VARCHAR(20)  NULL,
    is_verified    BOOLEAN      NOT NULL DEFAULT FALSE,
    verified_at    DATETIME     NULL,
    created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (owner_id),
    UNIQUE KEY uq_business_owners_user (user_id),
    UNIQUE KEY uq_business_owners_tax (tax_number),
    CONSTRAINT fk_business_owners_user FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE RESTRICT
) ENGINE = InnoDB;


-- Table 3: businesses
CREATE TABLE businesses (
    business_id    INT          NOT NULL AUTO_INCREMENT,
    owner_id       INT          NOT NULL,
    name           VARCHAR(120) NOT NULL,
    category       ENUM('hair_salon', 'barber', 'beauty_center', 'repair_shop', 'service_center', 'other') NOT NULL,
    city           VARCHAR(60)  NOT NULL,
    address        VARCHAR(255) NOT NULL,
    phone          VARCHAR(20)  NULL,
    description    TEXT         NULL,
    is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (business_id),
    KEY idx_businesses_city (city),
    CONSTRAINT fk_businesses_owner FOREIGN KEY (owner_id)
        REFERENCES business_owners (owner_id) ON DELETE RESTRICT
) ENGINE = InnoDB;


-- Table 4: business_hours (weak entity of businesses, 0 = Monday ... 6 = Sunday)
CREATE TABLE business_hours (
    business_hours_id INT     NOT NULL AUTO_INCREMENT,
    business_id       INT     NOT NULL,
    day_of_week       TINYINT NOT NULL,
    open_time         TIME    NULL,
    close_time        TIME    NULL,
    is_closed         BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (business_hours_id),
    UNIQUE KEY uq_business_hours_day (business_id, day_of_week),
    CONSTRAINT chk_business_hours_day CHECK (day_of_week BETWEEN 0 AND 6),
    CONSTRAINT chk_business_hours_times CHECK (
        is_closed = TRUE OR (open_time IS NOT NULL AND close_time IS NOT NULL AND close_time > open_time)),
    CONSTRAINT fk_business_hours_business FOREIGN KEY (business_id)
        REFERENCES businesses (business_id) ON DELETE CASCADE
) ENGINE = InnoDB;


-- Table 5: service_categories
CREATE TABLE service_categories (
    category_id    INT          NOT NULL AUTO_INCREMENT,
    business_id    INT          NOT NULL,
    name           VARCHAR(60)  NOT NULL,
    description    VARCHAR(255) NULL,
    PRIMARY KEY (category_id),
    UNIQUE KEY uq_service_categories_name (business_id, name),
    CONSTRAINT fk_service_categories_business FOREIGN KEY (business_id)
        REFERENCES businesses (business_id) ON DELETE CASCADE
) ENGINE = InnoDB;


-- Table 6: services
CREATE TABLE services (
    service_id     INT           NOT NULL AUTO_INCREMENT,
    business_id    INT           NOT NULL,
    category_id    INT           NULL,
    name           VARCHAR(100)  NOT NULL,
    description    TEXT          NULL,
    duration_min   SMALLINT      NOT NULL,
    price          DECIMAL(10,2) NOT NULL,
    is_active      BOOLEAN       NOT NULL DEFAULT TRUE,
    created_at     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (service_id),
    UNIQUE KEY uq_services_name (business_id, name),
    CONSTRAINT chk_services_duration CHECK (duration_min > 0),
    CONSTRAINT chk_services_price CHECK (price >= 0),
    CONSTRAINT fk_services_business FOREIGN KEY (business_id)
        REFERENCES businesses (business_id) ON DELETE CASCADE,
    CONSTRAINT fk_services_category FOREIGN KEY (category_id)
        REFERENCES service_categories (category_id) ON DELETE SET NULL
) ENGINE = InnoDB;


-- Table 8: employees (created before Table 7 because employee_services references it)
CREATE TABLE employees (
    employee_id    INT         NOT NULL AUTO_INCREMENT,
    user_id        INT         NOT NULL,
    business_id    INT         NOT NULL,
    job_title      VARCHAR(60) NOT NULL,
    hire_date      DATE        NOT NULL,
    is_active      BOOLEAN     NOT NULL DEFAULT TRUE,
    PRIMARY KEY (employee_id),
    UNIQUE KEY uq_employees_user (user_id),
    CONSTRAINT fk_employees_user FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE RESTRICT,
    CONSTRAINT fk_employees_business FOREIGN KEY (business_id)
        REFERENCES businesses (business_id) ON DELETE CASCADE
) ENGINE = InnoDB;


-- Table 7: employee_services (M:N between employees and services)
CREATE TABLE employee_services (
    employee_id    INT      NOT NULL,
    service_id     INT      NOT NULL,
    assigned_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (employee_id, service_id),
    CONSTRAINT fk_employee_services_employee FOREIGN KEY (employee_id)
        REFERENCES employees (employee_id) ON DELETE CASCADE,
    CONSTRAINT fk_employee_services_service FOREIGN KEY (service_id)
        REFERENCES services (service_id) ON DELETE CASCADE
) ENGINE = InnoDB;


-- Table 9: employee_schedules (weak entity of employees)
CREATE TABLE employee_schedules (
    schedule_id    INT     NOT NULL AUTO_INCREMENT,
    employee_id    INT     NOT NULL,
    day_of_week    TINYINT NOT NULL,
    start_time     TIME    NOT NULL,
    end_time       TIME    NOT NULL,
    PRIMARY KEY (schedule_id),
    UNIQUE KEY uq_employee_schedules_shift (employee_id, day_of_week, start_time),
    CONSTRAINT chk_employee_schedules_day CHECK (day_of_week BETWEEN 0 AND 6),
    CONSTRAINT chk_employee_schedules_times CHECK (end_time > start_time),
    CONSTRAINT fk_employee_schedules_employee FOREIGN KEY (employee_id)
        REFERENCES employees (employee_id) ON DELETE CASCADE
) ENGINE = InnoDB;


-- Table 10: employee_time_off (weak entity of employees)
CREATE TABLE employee_time_off (
    time_off_id    INT          NOT NULL AUTO_INCREMENT,
    employee_id    INT          NOT NULL,
    start_date     DATE         NOT NULL,
    end_date       DATE         NOT NULL,
    reason         ENUM('vacation', 'sick', 'other') NOT NULL,
    note           VARCHAR(255) NULL,
    created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (time_off_id),
    UNIQUE KEY uq_employee_time_off_start (employee_id, start_date),
    CONSTRAINT chk_employee_time_off_dates CHECK (end_date >= start_date),
    CONSTRAINT fk_employee_time_off_employee FOREIGN KEY (employee_id)
        REFERENCES employees (employee_id) ON DELETE CASCADE
) ENGINE = InnoDB;


-- Table 11: appointments
CREATE TABLE appointments (
    appointment_id   INT           NOT NULL AUTO_INCREMENT,
    customer_id      INT           NOT NULL,
    employee_id      INT           NOT NULL,
    service_id       INT           NOT NULL,
    appointment_date DATE          NOT NULL,
    start_time       TIME          NOT NULL,
    end_time         TIME          NOT NULL,
    booked_price     DECIMAL(10,2) NOT NULL,
    status           ENUM('confirmed', 'completed', 'no_show', 'cancelled') NOT NULL DEFAULT 'confirmed',
    created_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (appointment_id),
    KEY idx_appointments_customer_date (customer_id, appointment_date),
    KEY idx_appointments_employee_date (employee_id, appointment_date),
    CONSTRAINT chk_appointments_times CHECK (end_time > start_time),
    CONSTRAINT chk_appointments_price CHECK (booked_price >= 0),
    CONSTRAINT fk_appointments_customer FOREIGN KEY (customer_id)
        REFERENCES users (user_id) ON DELETE RESTRICT,
    CONSTRAINT fk_appointments_employee FOREIGN KEY (employee_id)
        REFERENCES employees (employee_id) ON DELETE RESTRICT,
    CONSTRAINT fk_appointments_service FOREIGN KEY (service_id)
        REFERENCES services (service_id) ON DELETE RESTRICT
) ENGINE = InnoDB;


-- Table 12: reviews (at most one per appointment)
CREATE TABLE reviews (
    review_id      INT              NOT NULL AUTO_INCREMENT,
    appointment_id INT              NOT NULL,
    rating         TINYINT UNSIGNED NOT NULL,
    comment        TEXT             NULL,
    owner_reply    TEXT             NULL,
    replied_at     DATETIME         NULL,
    created_at     DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at     DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (review_id),
    UNIQUE KEY uq_reviews_appointment (appointment_id),
    CONSTRAINT chk_reviews_rating CHECK (rating BETWEEN 1 AND 5),
    CONSTRAINT fk_reviews_appointment FOREIGN KEY (appointment_id)
        REFERENCES appointments (appointment_id) ON DELETE RESTRICT
) ENGINE = InnoDB;


-- Table 13: queues
CREATE TABLE queues (
    queue_id        INT      NOT NULL AUTO_INCREMENT,
    business_id     INT      NOT NULL,
    service_id      INT      NULL,
    queue_date      DATE     NOT NULL,
    max_capacity    SMALLINT NOT NULL,
    status          ENUM('open', 'closed') NOT NULL DEFAULT 'open',
    avg_service_min SMALLINT NOT NULL DEFAULT 15,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (queue_id),
    CONSTRAINT chk_queues_capacity CHECK (max_capacity > 0),
    CONSTRAINT chk_queues_avg_service CHECK (avg_service_min > 0),
    CONSTRAINT fk_queues_business FOREIGN KEY (business_id)
        REFERENCES businesses (business_id) ON DELETE CASCADE,
    CONSTRAINT fk_queues_service FOREIGN KEY (service_id)
        REFERENCES services (service_id) ON DELETE SET NULL
) ENGINE = InnoDB;


-- Table 14: queue_entries (weak entity of queues)
CREATE TABLE queue_entries (
    entry_id       INT      NOT NULL AUTO_INCREMENT,
    queue_id       INT      NOT NULL,
    customer_id    INT      NOT NULL,
    ticket_no      SMALLINT NOT NULL,
    status         ENUM('waiting', 'called', 'served', 'left', 'no_show') NOT NULL DEFAULT 'waiting',
    joined_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    called_at      DATETIME NULL,
    served_at      DATETIME NULL,
    served_by      INT      NULL,
    PRIMARY KEY (entry_id),
    UNIQUE KEY uq_queue_entries_ticket (queue_id, ticket_no),
    CONSTRAINT chk_queue_entries_ticket CHECK (ticket_no > 0),
    CONSTRAINT fk_queue_entries_queue FOREIGN KEY (queue_id)
        REFERENCES queues (queue_id) ON DELETE CASCADE,
    CONSTRAINT fk_queue_entries_customer FOREIGN KEY (customer_id)
        REFERENCES users (user_id) ON DELETE RESTRICT,
    CONSTRAINT fk_queue_entries_employee FOREIGN KEY (served_by)
        REFERENCES employees (employee_id) ON DELETE SET NULL
) ENGINE = InnoDB;
