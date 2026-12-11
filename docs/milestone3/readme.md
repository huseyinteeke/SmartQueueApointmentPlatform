# BeeBooking – Milestone 3 Test Credentials

**Project:** BBF302E · Smart Queue & Appointment Platform  
**Demo password for all seed accounts:** `Test1234!`  
(Set in `Dataset_insert/faker_worker.py` → `DEMO_PASSWORD`)

---

## Test Accounts

### Admin

| Field    | Value                     |
|----------|---------------------------|
| E-mail   | `admin@beebooking.dev`    |
| Password | `Test1234!`               |
| Role     | `admin`                   |

> The admin account must be inserted manually (or via the seed script).  
> To create it from the MySQL CLI:
> ```sql
> INSERT INTO users (full_name, email, password_hash, role)
> VALUES (
>   'Admin BeeBooking',
>   'admin@beebooking.dev',
>   -- werkzeug pbkdf2:sha256 hash of 'Test1234!'
>   'pbkdf2:sha256:260000$YourSaltHere$YourHashHere',
>   'admin'
> );
> ```
> The easiest way is to register a normal account with `/auth/register`,
> then run the SQL below to promote it:
> ```sql
> UPDATE users SET role = 'admin' WHERE email = 'admin@beebooking.dev';
> ```

---

### Business Owner (seed account)

| Field       | Value                          |
|-------------|--------------------------------|
| E-mail      | _(any owner from seed data)_   |
| Password    | `Test1234!`                    |
| Role        | `owner`                        |

Seed data generates **30 owner accounts**. To list them:
```sql
SELECT u.email, u.full_name
FROM users u
WHERE u.role = 'owner'
LIMIT 10;
```

---

### Customer (seed account)

| Field    | Value                           |
|----------|---------------------------------|
| E-mail   | _(any customer from seed data)_ |
| Password | `Test1234!`                     |
| Role     | `customer`                      |

Seed data generates **470 customer accounts**. To list a few:
```sql
SELECT email, full_name FROM users WHERE role = 'customer' LIMIT 10;
```

---

## Running the Seed Script

```bash
# 1. Apply the schema (drops and recreates all tables)
mysql -u smartqueue_app -p smartqueue < sql/schema.sql

# 2. Populate with realistic data
python -m Dataset_insert.faker_worker

# 3. (Optional) Reset and re-seed
python -m Dataset_insert.faker_worker --reset
```

---

## Auth-Protected Routes

| Route                      | Minimum role required         |
|----------------------------|-------------------------------|
| `GET /auth/login`          | Public                        |
| `GET /auth/register`       | Public                        |
| `POST /auth/logout`        | Logged in                     |
| `GET /businesses/`         | Public                        |
| `GET /businesses/<id>`     | Public                        |
| `GET /businesses/top-rated`| Public                        |
| `POST /businesses/create`  | `owner` or `admin`            |
| `POST /businesses/<id>/edit`   | Owner of that business or `admin` |
| `POST /businesses/<id>/delete` | Owner of that business or `admin` |
| `GET /users/`              | `admin`                       |
| `GET /users/<id>`          | Self or `admin`               |
| `POST /users/<id>/edit`    | Self or `admin`               |
| `POST /users/<id>/delete`  | Self or `admin`               |
| `GET /admin/`              | `admin`                       |
| `GET /admin/owners`        | `admin`                       |
| `POST /admin/owners/<id>/verify` | `admin`               |
| `POST /admin/users/<id>/active`  | `admin`               |
| `POST /admin/users/<id>/role`    | `admin`               |
| `GET /queues/`             | Public                        |
| `GET /businesses/<id>/queues` | Public (names hidden from guests) |
| `GET /queues/my-tickets`   | `customer`                    |
| `POST /queues/<id>/join`   | `customer`                    |
| `GET /queues/entries/<id>` | Ticket's customer, business staff/owner, or `admin` |
| `POST /queues/entries/<id>/leave` | Ticket's `customer`    |
| `GET/POST /businesses/<id>/queues/manage` | Owner of that business or `admin` |
| `POST /queues/<id>/update` | Owner of that business or `admin` |
| `POST /queues/<id>/delete` | Owner of that business or `admin` |
| `GET /queues/<id>/desk`    | Active employee of that business, owner, or `admin` |
| `POST /queues/<id>/call-next` | Active employee of that business, owner, or `admin` |
| `POST /queues/entries/<id>/status` | Active employee of that business, owner, or `admin` |
| `GET /businesses/<id>/queues/stats` | Owner of that business or `admin` |

---

## Notes

- All seed accounts share the password `Test1234!` (werkzeug `generate_password_hash`).
- The secret key falls back to a random hex string when `SECRET_KEY` is missing from `.env` — set it explicitly in production.
- After login, admins are redirected to `/admin/`; other roles land on the page they came from.
