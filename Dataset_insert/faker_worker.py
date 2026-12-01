"""
Sample data generator for the BeeBooking database (Milestone 2, Section 7).

Fills the 14 tables in foreign key order with Faker data and parameterized raw SQL.
Run from the project root after sql/schema.sql has been executed:

    python -m Dataset_insert.faker_worker            # fill empty tables
    python -m Dataset_insert.faker_worker --reset    # empty all tables first, then fill

DRAFT: function bodies marked TODO still have to be written.
"""
import argparse
import os
import random
from datetime import date, datetime, time, timedelta

import mysql.connector
from dotenv import load_dotenv
from faker import Faker
from werkzeug.security import generate_password_hash

fake = Faker('tr_TR')
Faker.seed(42)
random.seed(42)

# ---------------------------------------------------------------- sizes (Table "Data population", M2 Section 7)
N_OWNERS = 30
N_EMPLOYEES = 100
N_CUSTOMERS = 470
N_DELETED_CUSTOMERS = 10
CITIES = ['İstanbul', 'Ankara', 'İzmir', 'Bursa', 'Antalya', 'Eskişehir']
HISTORY_DAYS = 180          # six months of past appointments
FUTURE_DAYS = 14            # two weeks of confirmed future appointments
QUEUE_BUSINESSES = 10
QUEUE_DAYS = 30
SLOT_MIN = 15               # same step as Q-07

# Every generated account gets this password so the team can log in while testing.
DEMO_PASSWORD = 'Test1234!'

# Business types: key = businesses.category ENUM value, 'label' is used in names like "Kuaför Ayşe".
# categories: {category name: [(service name, duration_min, price), ...]}
# TODO: complete the lists (about 3 categories and 6 services per business)
CATALOG = {
    'hair_salon': {'label': 'Kuaför', 'categories': {
        'Saç kesimi': [('Kadın saç kesimi', 45, 400), ('Erkek saç kesimi', 30, 250)],
        'Boya': [('Dip boya', 90, 900)],
        'Bakım': [('Fön', 30, 200)],
    }},
    'barber': {'label': 'Berber', 'categories': {}},
    'beauty_center': {'label': 'Güzellik Merkezi', 'categories': {}},
    'repair_shop': {'label': 'Tamir Atölyesi', 'categories': {}},
    'service_center': {'label': 'Teknik Servis', 'categories': {}},
    'other': {'label': 'Stüdyo', 'categories': {}},
}


# ---------------------------------------------------------------- database helpers
def connect():
    load_dotenv()
    return mysql.connector.connect(
        host=os.environ.get('DB_HOST', 'localhost'),
        port=int(os.environ.get('DB_PORT', 3306)),
        database=os.environ['DB_NAME'],
        user=os.environ['DB_USER'],
        password=os.environ['DB_PASSWORD'],
        charset='utf8mb4',
        autocommit=False,
    )


def insert_one(cur, sql, params):
    """INSERT one row and return its AUTO_INCREMENT id (needed for child rows)."""
    cur.execute(sql, params)
    return cur.lastrowid


def insert_many(cur, sql, rows):
    """INSERT many rows at once (no ids needed afterwards)."""
    if rows:
        cur.executemany(sql, rows)


TABLES_CHILD_FIRST = [
    'queue_entries', 'queues', 'reviews', 'appointments', 'employee_time_off', 'employee_schedules',
    'employee_services', 'employees', 'services', 'service_categories', 'business_hours', 'businesses',
    'business_owners', 'users',
]


def reset(cur):
    """Empty all tables (children first) and restart AUTO_INCREMENT values."""
    cur.execute('SET FOREIGN_KEY_CHECKS = 0')
    for t in TABLES_CHILD_FIRST:
        cur.execute(f'TRUNCATE TABLE {t}')
    cur.execute('SET FOREIGN_KEY_CHECKS = 1')


def random_datetime(start, end):
    """Random DATETIME between two datetimes."""
    return start + timedelta(seconds=random.randint(0, int((end - start).total_seconds())))


# ---------------------------------------------------------------- 1. users (Hüseyin)
def seed_users(cur):
    """1 admin, owners, employees and customers. Returns {'owner': [ids], 'employee': [ids], 'customer': [ids]}.

    Rules: unique e-mail, hashed password, phone may be NULL, about 10 customers anonymized
    (full_name 'Deleted user', email deleted_<user_id>@example.invalid, phone NULL, is_active FALSE).
    """
    pw = generate_password_hash(DEMO_PASSWORD)   # hash once; hashing 600 times is slow
    sql = ('INSERT INTO users (full_name, email, password_hash, phone, role, is_active, created_at) '
           'VALUES (%s, %s, %s, %s, %s, %s, %s)')
    ids = {'owner': [], 'employee': [], 'customer': []}
    insert_one(cur, sql, ('Admin', 'admin@beebooking.test', pw, None, 'admin', True, datetime.now()))

    for role, n in (('owner', N_OWNERS), ('employee', N_EMPLOYEES), ('customer', N_CUSTOMERS)):
        for i in range(n):
            name = fake.name()
            email = f'{role}{i + 1}@beebooking.test'          # unique and easy to log in with
            phone = fake.phone_number() if random.random() < 0.9 else None
            created = random_datetime(datetime.now() - timedelta(days=3 * 365), datetime.now() - timedelta(days=200))
            ids[role].append(insert_one(cur, sql, (name, email, pw, phone, role, True, created)))

    # TODO: pick N_DELETED_CUSTOMERS customer ids and UPDATE them to the anonymized form (FR-03)
    return ids


# ---------------------------------------------------------------- 2. business_owners (Hüseyin)
def seed_business_owners(cur, owner_user_ids):
    """One profile per owner user. Returns the list of owner_id values.

    TODO: company_title = fake.company(), unique 10-digit tax_number, about 80% is_verified with
    verified_at later than created_at (others NULL).
    """
    owner_ids = []
    return owner_ids


# ---------------------------------------------------------------- 3. businesses (Hüseyin)
def seed_businesses(cur, owner_ids):
    """30 businesses, each owner has 1 or 2, spread over CITIES and all types in CATALOG.

    Returns a list of dicts: {'id', 'type', 'owner_id'} so later steps know the business type.
    TODO: name pattern like f'{type} {first_name}', fake.address(), a few is_active = FALSE.
    """
    businesses = []
    return businesses


# ---------------------------------------------------------------- 4. business_hours (Hüseyin)
def seed_business_hours(cur, businesses):
    """Exactly 7 rows per business (day_of_week 0 = Monday ... 6 = Sunday).

    Returns {business_id: {day: (open_time, close_time) or None}} for the schedule and appointment steps.
    TODO: Sunday closed for about half; closed days have NULL times (matches the CHECK).
    """
    hours = {}
    return hours


# ---------------------------------------------------------------- 5-6. service_categories, services
def seed_services(cur, businesses):
    """Categories and services from CATALOG for each business type.

    Returns {business_id: [{'id', 'duration', 'price', 'active'}]}.
    TODO: small random variation on price and duration, about 10% inactive.
    """
    services = {}
    return services


# ---------------------------------------------------------------- 7-8. employees, employee_services
def seed_employees(cur, employee_user_ids, businesses, services):
    """Spread the employee users over businesses (2 to 5 each), then assign 2 to 5 services of the same business.

    Returns {business_id: [employee_id, ...]} and {employee_id: [service_id, ...]}.
    TODO: hire_date in the last 5 years; make sure every active service has at least one employee.
    """
    staff, skills = {}, {}
    return staff, skills


# ---------------------------------------------------------------- 9-10. employee_schedules, employee_time_off
def seed_schedules(cur, staff, hours):
    """5 working days per employee, shifts inside business hours and never overlapping.

    Returns {employee_id: {day: [(start, end), ...]}}.
    """
    shifts = {}
    return shifts


def seed_time_off(cur, staff):
    """About 60 periods of 1 to 10 days. Returns {employee_id: [(start_date, end_date), ...]}."""
    time_off = {}
    return time_off


# ---------------------------------------------------------------- 11-12. appointments, reviews (Yunus)
def seed_appointments(cur, customer_ids, skills, services, shifts, time_off):
    """Walk through each employee's shifts day by day (HISTORY_DAYS back, FUTURE_DAYS forward).

    For each free slot: pick a service the employee performs, check it fits before the shift ends,
    skip time-off dates, never overlap the previous appointment of the same employee.
    Past: mostly 'completed', some 'cancelled' / 'no_show'. Future: 'confirmed'.
    booked_price copied from the service (sometimes an older, lower price).
    Returns the list of completed appointment ids with their date for the review step.
    """
    completed = []
    return completed


def seed_reviews(cur, completed):
    """At most one review per completed appointment (about 1,500 in total).

    TODO: ratings weighted to 4-5 (random.choices with weights), some without comment,
    about 40% with owner_reply and replied_at later than created_at.
    """


# ---------------------------------------------------------------- 13-14. queues, queue_entries (Kerem)
def seed_queues(cur, businesses, services, staff, hours, customer_ids):
    """Daily queues for QUEUE_BUSINESSES businesses over the last QUEUE_DAYS days, some for one service only.

    Entries: ticket_no from 1 in every queue, joined_at < called_at < served_at inside opening hours,
    never more entries than max_capacity, served_by an employee of the same business.
    """


# ---------------------------------------------------------------- main
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--reset', action='store_true', help='empty all tables before filling')
    args = parser.parse_args()

    db = connect()
    cur = db.cursor()
    try:
        if args.reset:
            reset(cur)
        users = seed_users(cur)
        owner_ids = seed_business_owners(cur, users['owner'])
        businesses = seed_businesses(cur, owner_ids)
        hours = seed_business_hours(cur, businesses)
        services = seed_services(cur, businesses)
        staff, skills = seed_employees(cur, users['employee'], businesses, services)
        shifts = seed_schedules(cur, staff, hours)
        time_off = seed_time_off(cur, staff)
        completed = seed_appointments(cur, users['customer'], skills, services, shifts, time_off)
        seed_reviews(cur, completed)
        seed_queues(cur, businesses, services, staff, hours, users['customer'])
        db.commit()                      # all or nothing: a failed run leaves the database unchanged
        print('Done.')
    except Exception:
        db.rollback()
        raise
    finally:
        cur.close()
        db.close()


if __name__ == '__main__':
    main()
