"""
Sample data generator for the BeeBooking database

Fills the 14 tables in foreign key order with Faker data and parameterized raw SQL.
Run from the project root after sql/schema.sql has been executed:

    python -m Dataset_insert.faker_worker            # fill empty tables
    python -m Dataset_insert.faker_worker --reset    # empty all tables first, then fill

DRAFT: function bodies marked TODO still have to be written.
"""
import argparse
import json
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

# ---------------------------------------------------------------- sizes (Table "Data population")
N_OWNERS = 80
N_EMPLOYEES = 360
N_CUSTOMERS = 1500
N_DELETED_CUSTOMERS = 10
CITIES = ['İstanbul', 'Ankara', 'İzmir', 'Bursa', 'Antalya', 'Eskişehir']
HISTORY_DAYS = 180          # six months of past appointments
FUTURE_DAYS = 14            # two weeks of confirmed future appointments
QUEUE_BUSINESSES = 20
QUEUE_DAYS = 30
SLOT_MIN = 15               

# Every generated account gets this password so the team can log in while testing.
DEMO_PASSWORD = 'Test1234!'

# Business types with their categories and services: (name, duration_min, price)
CATALOG = {
    'hair_salon': {
        'Saç Kesimi': [('Kadın Saç Kesimi', 45, 450), ('Erkek Saç Kesimi', 30, 250)],
        'Boya & Renklendirme': [('Dip Boya', 90, 950), ('Röfle / Balyaj', 150, 2200)],
        'Bakım & Şekillendirme': [('Fön', 30, 220), ('Keratin Bakımı', 90, 1400)],
    },
    'barber': {
        'Saç & Sakal': [('Saç Kesimi', 30, 250), ('Sakal Tıraşı', 20, 150)],
        'Komple Paket': [('Saç + Sakal + Yıkama', 45, 380), ('Damat Tıraşı', 75, 900)],
        'Bakım': [('Cilt Bakımı', 30, 300), ('Saç Şekillendirme', 20, 150)],
    },
    'beauty_center': {
        'Cilt Bakımı': [('Klasik Cilt Bakımı', 60, 750), ('Hydrafacial', 60, 1300)],
        'El & Ayak': [('Manikür', 45, 350), ('Pedikür', 45, 420)],
        'Kirpik & Kaş': [('Kaş Laminasyonu', 45, 500), ('İpek Kirpik', 90, 1100)],
    },
    'repair_shop': {
        'Ekran & Batarya': [('Ekran Değişimi', 60, 1800), ('Batarya Değişimi', 45, 950)],
        'Donanım Onarımı': [('Şarj Soketi Tamiri', 45, 700), ('Anakart Onarımı', 120, 2500)],
        'Bakım & Kontrol': [('Arıza Tespiti', 30, 250), ('Genel Temizlik & Bakım', 45, 450)],
    },
    'service_center': {
        'Periyodik Bakım': [('Genel Kontrol', 45, 600), ('Filtre & Yağ Bakımı', 60, 1500)],
        'Arıza & Onarım': [('Bilgisayarlı Arıza Tespiti', 30, 400), ('Parça Değişimi', 90, 1800)],
        'Kurulum & Destek': [('Yazılım Güncelleme', 45, 500), ('Cihaz Kurulumu', 60, 650)],
    },
    'other': {
        'Danışmanlık': [('Bireysel Görüşme', 45, 600), ('Detaylı Değerlendirme', 60, 850)],
        'Seanslar': [('Standart Seans', 45, 550), ('Uzun Seans', 75, 900)],
        'Paketler': [('Başlangıç Paketi', 60, 800), ('Takip Seansı', 30, 400)],
    },
}

# businesses.category ENUM value: (name prefix, opening hours Mon-Fri, Saturday hours)
BUSINESS_TYPES = {
    'hair_salon':     ('Kuaför',           ('09:00', '20:00'), ('09:00', '19:00')),
    'barber':         ('Berber',           ('09:00', '21:00'), ('09:00', '21:00')),
    'beauty_center':  ('Güzellik Merkezi', ('10:00', '20:00'), ('10:00', '18:00')),
    'repair_shop':    ('Tamir Atölyesi',   ('08:30', '18:30'), ('09:00', '15:00')),
    'service_center': ('Teknik Servis',    ('09:00', '18:00'), ('10:00', '16:00')),
    'other':          ('Stüdyo',           ('10:00', '19:00'), ('10:00', '19:00')),
}
SUNDAY_HOURS = ('10:00', '18:00')

# Faker's tr_TR addresses are not realistic, so addresses are built from these lists.
DISTRICTS = {
    'İstanbul': ['Kadıköy', 'Beşiktaş', 'Üsküdar', 'Şişli', 'Bakırköy'],
    'Ankara': ['Çankaya', 'Keçiören', 'Yenimahalle', 'Etimesgut'],
    'İzmir': ['Konak', 'Karşıyaka', 'Bornova', 'Buca'],
    'Bursa': ['Nilüfer', 'Osmangazi', 'Yıldırım'],
    'Antalya': ['Muratpaşa', 'Konyaaltı', 'Kepez'],
    'Eskişehir': ['Tepebaşı', 'Odunpazarı'],
}
STREETS = ['Atatürk Caddesi', 'Cumhuriyet Caddesi', 'İstiklal Caddesi', 'Gazi Bulvarı', 'İnönü Caddesi',
           'Fevzi Çakmak Sokak', 'Mimar Sinan Sokak', 'Lale Sokak', 'Gül Sokak', 'Okul Sokak', 'Bahar Sokak']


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


def phone_number():
    """Turkish mobile number like '0532 123 45 67' (Faker's formats can exceed VARCHAR(20))."""
    return f'05{random.randint(30, 59)} {random.randint(100, 999)} {random.randint(10, 99)} {random.randint(10, 99)}'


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
            phone = phone_number() if random.random() < 0.9 else None
            created = random_datetime(datetime.now() - timedelta(days=3 * 365), datetime.now() - timedelta(days=200))
            ids[role].append(insert_one(cur, sql, (name, email, pw, phone, role, True, created)))

    # Deleted accounts (FR-03): the row stays, personal data is removed.
    # The last customers are used, so the active ones keep the simple e-mails customer1, customer2, ...
    for uid in ids['customer'][-N_DELETED_CUSTOMERS:]:
        cur.execute("UPDATE users SET full_name = 'Deleted user', email = %s, phone = NULL, is_active = FALSE "
                    "WHERE user_id = %s", (f'deleted_{uid}@example.invalid', uid))
    return ids


# ---------------------------------------------------------------- 2. business_owners (Hüseyin)
def seed_business_owners(cur, owner_user_ids):
    """One profile per owner user, about 80% verified by the admin.

    Returns a list of dicts: {'id', 'verified', 'created'} (created is needed for the businesses).
    """
    sql = ('INSERT INTO business_owners (user_id, company_title, tax_number, is_verified, verified_at, created_at) '
           'VALUES (%s, %s, %s, %s, %s, %s)')
    cur.execute('SELECT user_id, created_at FROM users WHERE user_id IN (%s)' % ','.join(['%s'] * len(owner_user_ids)),
                owner_user_ids)
    user_created = dict(cur.fetchall())

    tax_numbers = random.sample(range(10 ** 9, 10 ** 10), len(owner_user_ids))   # unique 10-digit numbers
    owners = []
    for uid, tax in zip(owner_user_ids, tax_numbers):
        created = user_created[uid] + timedelta(hours=random.randint(1, 72))
        verified = random.random() < 0.8
        verified_at = created + timedelta(days=random.randint(1, 10)) if verified else None
        oid = insert_one(cur, sql, (uid, fake.company(), str(tax), verified, verified_at, created))
        owners.append({'id': oid, 'verified': verified, 'created': verified_at or created})
    return owners


# ---------------------------------------------------------------- 3. businesses (Hüseyin)
# Real business names, addresses, phones and opening hours come from OpenStreetMap (osm_fetch.py).
# Data (c) OpenStreetMap contributors, ODbL. If the file is missing, generated businesses are used.
OSM_PATH = os.path.join(os.path.dirname(__file__), 'data', 'osm_businesses.json')
N_BUSINESSES = 120
OSM_DAYS = {'Mo': 0, 'Tu': 1, 'We': 2, 'Th': 3, 'Fr': 4, 'Sa': 5, 'Su': 6}


def parse_opening_hours(text):
    """Read simple OSM opening_hours values such as 'Mo-Fr 09:00-19:00; Sa 10:00-16:00; Su off'.

    Returns {day: (open 'HH:MM', close 'HH:MM') or None} for all 7 days, or None when the value uses
    rules this parser does not support (24/7, public holidays, dates, overnight hours).
    With a lunch break ('09:00-12:00,13:00-18:00') the first opening and the last closing time are used.
    """
    if not text or any(x in text for x in ('24/7', 'PH', 'SH', '"', '+', 'week', 'sunrise', 'sunset')):
        return None
    week = {d: None for d in range(7)}
    for rule in [r.strip() for r in text.split(';') if r.strip()]:
        parts = rule.split(None, 1)
        if len(parts) != 2:
            return None
        day_part, time_part = parts
        days = set()
        for chunk in day_part.split(','):
            if '-' in chunk:
                a, b = chunk.split('-', 1)
                if a not in OSM_DAYS or b not in OSM_DAYS:
                    return None
                d = OSM_DAYS[a]
                while True:
                    days.add(d)
                    if d == OSM_DAYS[b]:
                        break
                    d = (d + 1) % 7
            elif chunk in OSM_DAYS:
                days.add(OSM_DAYS[chunk])
            else:
                return None
        if time_part.strip() in ('off', 'closed'):
            for d in days:
                week[d] = None
            continue
        spans = [s.strip() for s in time_part.split(',')]
        try:
            opens = [s.split('-')[0] for s in spans]
            closes = [s.split('-')[1] for s in spans]
            o, c = min(opens), max(closes)
            if not ('06:00' <= o < c <= '23:59') or len(o) != 5 or len(c) != 5:
                return None
            time.fromisoformat(o), time.fromisoformat(c)
        except (IndexError, ValueError):
            return None
        for d in days:
            week[d] = (o, c)
    if sum(1 for v in week.values() if v) < 4:          # too few open days for realistic schedules
        return None
    return week


def osm_address(tags, city):
    street = tags.get('addr:street')
    if not street:
        return None
    no = tags.get('addr:housenumber')
    district = tags.get('addr:district') or tags.get('addr:suburb')
    parts = [f'{street} No: {no}' if no else street]
    if district:
        parts.append(district)
    parts.append(city)
    return ', '.join(parts)[:255]


def osm_phone(tags):
    raw = tags.get('phone') or tags.get('contact:phone')
    if not raw:
        return None
    raw = raw.split(';')[0].strip()
    return raw if len(raw) <= 20 else None


def pick_osm_places():
    """Choose N_BUSINESSES places: every category and city as evenly as possible, complete records first."""
    if not os.path.exists(OSM_PATH):
        return None
    with open(OSM_PATH, encoding='utf-8') as f:
        places = json.load(f)['places']
    usable = [p for p in places if osm_address(p['tags'], p['city']) and len(p['tags']['name']) <= 120]
    for p in usable:
        p['score'] = (bool(osm_phone(p['tags'])) + bool(parse_opening_hours(p['tags'].get('opening_hours'))),
                      random.random())
    pools = {}
    for p in usable:
        pools.setdefault((p['category'], p['city']), []).append(p)
    for pool in pools.values():
        pool.sort(key=lambda p: p['score'], reverse=True)

    chosen, names = [], set()
    categories = list(BUSINESS_TYPES)
    per_category = N_BUSINESSES // len(categories)
    for i, category in enumerate(categories):
        city_order = CITIES[i % len(CITIES):] + CITIES[:i % len(CITIES)]   # rotate so cities are spread evenly
        picked = 0
        while picked < per_category and any(pools.get((category, c)) for c in city_order):
            for c in city_order:
                pool = pools.get((category, c))
                while pool:
                    p = pool.pop(0)
                    if p['tags']['name'] not in names:
                        names.add(p['tags']['name'])
                        chosen.append(p)
                        picked += 1
                        break
                if picked == per_category:
                    break
    return chosen if len(chosen) == N_BUSINESSES else None


def seed_businesses(cur, owners):
    """30 businesses spread over CITIES and all BUSINESS_TYPES.

    Every verified owner gets 1 business and some of them get a second one, so the total is 30.
    Owners still waiting for verification have no business yet.
    Names, addresses, phones and opening hours are real OpenStreetMap data when osm_businesses.json exists.
    Returns a list of dicts: {'id', 'type', 'owner_id', 'city', 'osm_hours'} so later steps know the business type.
    """
    sql = ('INSERT INTO businesses (owner_id, name, category, city, address, phone, description, is_active, created_at) '
           'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)')
    verified = [o for o in owners if o['verified']]
    extra = max(0, N_BUSINESSES - len(verified))
    slots = (verified + random.sample(verified, min(extra, len(verified))))[:N_BUSINESSES]
    latest_start = datetime.now() - timedelta(days=HISTORY_DAYS + 1)   # open before the appointment history starts

    osm = pick_osm_places()
    if osm:
        random.shuffle(osm)
        rows = [(p['category'], p['city'], p['tags']['name'], osm_address(p['tags'], p['city']),
                 osm_phone(p['tags']) or phone_number(), parse_opening_hours(p['tags'].get('opening_hours')))
                for p in osm]
        print(f'businesses: {len(rows)} real places from OpenStreetMap')
    else:
        print('businesses: osm_businesses.json not found, using generated businesses')
        types = [list(BUSINESS_TYPES)[i % len(BUSINESS_TYPES)] for i in range(len(slots))]
        cities = [CITIES[i % len(CITIES)] for i in range(len(slots))]
        random.shuffle(types)
        random.shuffle(cities)
        rows, used_names = [], set()
        for btype, city in zip(types, cities):
            prefix = BUSINESS_TYPES[btype][0]
            name = f'{prefix} {fake.first_name()}'
            while name in used_names:
                name = f'{prefix} {fake.first_name()}'
            used_names.add(name)
            address = (f'{random.choice(STREETS)} No: {random.randint(1, 150)}, '
                       f'{random.choice(DISTRICTS[city])}, {city}')
            rows.append((btype, city, name, address, phone_number(), None))

    businesses = []
    for owner, (btype, city, name, address, phone, osm_hours) in zip(slots, rows):
        prefix = BUSINESS_TYPES[btype][0]
        description = f'{prefix} hizmetleri, {city}.' if random.random() < 0.7 else None
        active = random.random() > 0.07                      # about 2 inactive businesses
        created = min(owner['created'] + timedelta(days=random.randint(1, 30)), latest_start)
        bid = insert_one(cur, sql, (owner['id'], name, btype, city, address, phone, description, active, created))
        businesses.append({'id': bid, 'type': btype, 'owner_id': owner['id'], 'city': city, 'osm_hours': osm_hours})
    return businesses


# ---------------------------------------------------------------- 4. business_hours (Hüseyin)
def seed_business_hours(cur, businesses):
    """Exactly 7 rows per business (day_of_week 0 = Monday ... 6 = Sunday).

    Real OpenStreetMap opening hours are used when they could be read. Otherwise weekday and Saturday hours
    depend on the business type and about half of the businesses are closed on Sunday.
    Returns {business_id: {day: (open_time, close_time) or None}} for the schedule and appointment steps.
    """
    sql = ('INSERT INTO business_hours (business_id, day_of_week, open_time, close_time, is_closed) '
           'VALUES (%s, %s, %s, %s, %s)')
    as_time = lambda s: time.fromisoformat(s)
    hours, rows = {}, []
    for b in businesses:
        _, weekday, saturday = BUSINESS_TYPES[b['type']]
        sunday = SUNDAY_HOURS if random.random() < 0.5 else None
        osm_week = b.get('osm_hours')
        week = {}
        for day in range(7):
            if osm_week:
                span = osm_week[day]
            else:
                span = weekday if day < 5 else saturday if day == 5 else sunday
            if span is None:
                week[day] = None
                rows.append((b['id'], day, None, None, True))
            else:
                week[day] = (as_time(span[0]), as_time(span[1]))
                rows.append((b['id'], day, span[0], span[1], False))
        hours[b['id']] = week
    insert_many(cur, sql, rows)
    return hours


# ---------------------------------------------------------------- 5-6. service_categories, services
def seed_services(cur, businesses):
    """Categories and services from CATALOG for each business type.

    Returns {business_id: [{'id', 'duration', 'price', 'active'}]}.
    """
    cat_sql = ('INSERT INTO service_categories (business_id, name, description) '
               'VALUES (%s, %s, %s)')
    svc_sql = ('INSERT INTO services (business_id, category_id, name, description, duration_min, price, is_active) '
               'VALUES (%s, %s, %s, %s, %s, %s, %s)')

    services = {}
    for b in businesses:
        bid = b['id']
        catalog = CATALOG.get(b['type'], CATALOG['other'])
        services[bid] = []

        for cat_name, items in catalog.items():
            cat_desc = f"{cat_name} hizmetleri." if random.random() < 0.6 else None
            cat_id = insert_one(cur, cat_sql, (bid, cat_name, cat_desc))

            for svc_name, base_dur, base_price in items:
                duration = max(SLOT_MIN, base_dur + random.choice([-15, 0, 0, 15]))
                price = round(base_price * random.uniform(0.85, 1.20), -1)
                svc_desc = f"{cat_name}: {svc_name}." if random.random() < 0.7 else None
                active = True if not services[bid] else random.random() > 0.10
                sid = insert_one(cur, svc_sql, (bid, cat_id, svc_name, svc_desc, duration, price, active))
                services[bid].append({
                    'id': sid,
                    'duration': duration,
                    'price': price,
                    'active': active,
                })
    return services


# ---------------------------------------------------------------- 7-8. employees, employee_services
JOB_TITLES = {
    'hair_salon':     ['Kuaför', 'Saç Stilisti', 'Renklendirme Uzmanı', 'Stajyer Kuaför'],
    'barber':         ['Usta Berber', 'Berber', 'Saç & Sakal Uzmanı'],
    'beauty_center':  ['Güzellik Uzmanı', 'Estetisyen', 'Manikür / Pedikür Uzmanı'],
    'repair_shop':    ['Teknisyen', 'Kıdemli Tamir Uzmanı', 'Elektronik Teknisyeni'],
    'service_center': ['Servis Teknisyeni', 'Arıza Tespit Uzmanı', 'Bakım Teknisyeni'],
    'other':          ['Uzman', 'Danışman', 'Kıdemli Uzman'],
}


def seed_employees(cur, employee_user_ids, businesses, services):
    """Spread the employee users over businesses (2 to 5 each), then assign 2 to 5 services of the same business.

    Returns {business_id: [employee_id, ...]} and {employee_id: [service_id, ...]}.
    """
    emp_sql = ('INSERT INTO employees (user_id, business_id, job_title, hire_date, is_active) '
               'VALUES (%s, %s, %s, %s, %s)')
    es_sql = ('INSERT INTO employee_services (employee_id, service_id, assigned_at) '
              'VALUES (%s, %s, %s)')

    # Allocate 2 employees to every business first, then distribute the rest (up to 5 per business).
    pool = list(employee_user_ids)
    random.shuffle(pool)
    assignments = {b['id']: [] for b in businesses}
    for b in businesses:
        for _ in range(2):
            if pool:
                assignments[b['id']].append(pool.pop())
    eligible = [b['id'] for b in businesses]
    while pool and eligible:
        bid = random.choice(eligible)
        assignments[bid].append(pool.pop())
        if len(assignments[bid]) >= 5:
            eligible.remove(bid)

    staff, skills = {}, {}
    es_rows = []
    today = date.today()
    now = datetime.now()

    for b in businesses:
        bid = b['id']
        titles = JOB_TITLES.get(b['type'], JOB_TITLES['other'])
        staff[bid] = []
        active_emp_ids = []

        for idx, uid in enumerate(assignments[bid]):
            title = random.choice(titles)
            hire_date = today - timedelta(days=random.randint(30, 5 * 365))
            active = True if idx < 2 else random.random() > 0.08
            eid = insert_one(cur, emp_sql, (uid, bid, title, hire_date, active))
            staff[bid].append(eid)
            skills[eid] = []
            if active:
                active_emp_ids.append(eid)

        biz_svcs = [s['id'] for s in services.get(bid, []) if s['active']]
        if not biz_svcs:
            biz_svcs = [s['id'] for s in services.get(bid, [])]
        if not biz_svcs:
            continue

        covered = set()
        for eid in staff[bid]:
            k = random.randint(min(2, len(biz_svcs)), min(5, len(biz_svcs)))
            chosen = random.sample(biz_svcs, k)
            skills[eid].extend(chosen)
            covered.update(chosen)

        # Guarantee every active service has at least one employee.
        target_pool = active_emp_ids or staff[bid]
        for sid in biz_svcs:
            if sid not in covered:
                eid = random.choice(target_pool)
                skills[eid].append(sid)

        for eid in staff[bid]:
            for sid in skills[eid]:
                es_rows.append((eid, sid, now))

    insert_many(cur, es_sql, es_rows)
    return staff, skills


# ---------------------------------------------------------------- 9-10. employee_schedules, employee_time_off
def seed_schedules(cur, staff, hours):
    """Insert weekly shifts and return them by employee and weekday."""
    sql = (
        "INSERT INTO employee_schedules "
        "(employee_id, day_of_week, start_time, end_time) "
        "VALUES (%s, %s, %s, %s)"
    )
    shifts = {}
    rows = []
    today = date.today()

    for business_id, employee_ids in staff.items():
        week = hours[business_id]
        open_days = [day for day, span in week.items() if span is not None]

        for employee_id in employee_ids:
            working_days = random.sample(open_days, min(5, len(open_days)))
            shifts[employee_id] = {}

            for day in sorted(working_days):
                start, closing = week[day]
                end = min(
                    datetime.combine(today, start) + timedelta(hours=8),
                    datetime.combine(today, closing),
                ).time()

                rows.append((employee_id, day, start.isoformat(), end.isoformat()))
                shifts[employee_id][day] = [(start, end)]

    insert_many(cur, sql, rows)
    return shifts


def seed_time_off(cur, staff):
    """Insert upcoming vacation periods and return them by employee."""
    sql = (
        "INSERT INTO employee_time_off "
        "(employee_id, start_date, end_date, reason) "
        "VALUES (%s, %s, %s, %s)"
    )
    employee_ids = [
        employee_id
        for business_staff in staff.values()
        for employee_id in business_staff
    ]
    employees_on_leave = random.sample(employee_ids, min(60, len(employee_ids)))
    time_off = {}
    rows = []
    today = date.today()

    for employee_id in employees_on_leave:
        length = random.randint(1, min(10, FUTURE_DAYS))
        first_day = random.randint(1, FUTURE_DAYS - length + 1)
        start = today + timedelta(days=first_day)
        end = start + timedelta(days=length - 1)

        rows.append((employee_id, start, end, "vacation"))
        time_off[employee_id] = [(start, end)]

    insert_many(cur, sql, rows)
    return time_off


# ---------------------------------------------------------------- 11-12. appointments, reviews (Yunus)
REVIEW_COMMENTS_HIGH = [
    'Çok memnun kaldım, tam saatinde başladı ve çok ilgiliydiler.',
    'Hizmet kalitesi harikaydı, kesinlikle tekrar geleceğim.',
    'Temiz ortam, güler yüzlü ekip. Tavsiye ederim.',
    'Beklediğimden bile iyi oldu, ellerinize sağlık.',
    'Randevu saatine tam uyuldu, sonuçtan çok memnunum.',
    'Profesyonel yaklaşım ve kaliteli hizmet, teşekkürler.',
]
REVIEW_COMMENTS_MID = [
    'Genel olarak iyiydi ama biraz bekleme oldu.',
    'Fiyatına göre makul bir hizmet aldım.',
    'Ortalama bir deneyimdi, fena değildi.',
]
REVIEW_COMMENTS_LOW = [
    'Randevu saatinden geç alındım, pek memnun kalmadım.',
    'Beklentimi karşılamadı, daha özenli olunabilirdi.',
]
OWNER_REPLIES = [
    'Güzel yorumunuz için çok teşekkür ederiz, her zaman bekleriz!',
    'Değerli geri bildiriminiz için teşekkürler, sizleri tekrar ağırlamaktan mutluluk duyarız.',
    'Yorumunuz için teşekkür ederiz. Hizmet kalitemizi sürekli geliştirmeye devam ediyoruz.',
    'Geri bildiriminiz bizim için çok kıymetli, bir sonraki randevunuzda görüşmek üzere.',
]


def _to_time(val):
    """Normalize time, timedelta (from mysql-connector TIME) or 'HH:MM' string to datetime.time."""
    if isinstance(val, time):
        return val
    if isinstance(val, timedelta):
        total_sec = int(val.total_seconds())
        return time(total_sec // 3600, (total_sec % 3600) // 60, total_sec % 60)
    return time.fromisoformat(str(val))


def _to_date(val):
    """Normalize date, datetime or 'YYYY-MM-DD' string to datetime.date."""
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    return date.fromisoformat(str(val))


def seed_appointments(cur, customer_ids, skills, services, shifts, time_off):
    """Walk through each employee's shifts day by day (HISTORY_DAYS back, FUTURE_DAYS forward).

    For each free slot: pick a service the employee performs, check it fits before the shift ends,
    skip time-off dates, never overlap the previous appointment of the same employee.
    Past: mostly 'completed', some 'cancelled' / 'no_show'. Future: 'confirmed'.
    booked_price copied from the service (sometimes an older, lower price).
    Returns the list of completed (appointment_id, appointment_date) tuples for the review step.
    """
    svc_by_id = {}
    for bid, svc_list in services.items():
        for s in svc_list:
            svc_by_id[s['id']] = {
                'id': s['id'],
                'business_id': bid,
                'duration': s['duration'],
                'price': s['price'],
                'active': s['active'],
            }

    cur.execute('SELECT employee_id, business_id, is_active FROM employees')
    emp_meta = {eid: (bid, bool(active)) for eid, bid, active in cur.fetchall()}

    # Use employee_schedules from seed_schedules when available; fall back to business_hours if not seeded yet.
    effective_shifts = {}
    if shifts:
        for eid, day_map in shifts.items():
            effective_shifts[eid] = {
                day: [(_to_time(s), _to_time(e)) for s, e in windows]
                for day, windows in day_map.items()
            }
    else:
        cur.execute(
            'SELECT business_id, day_of_week, open_time, close_time '
            'FROM business_hours WHERE is_closed = FALSE'
        )
        biz_hours = {}
        for bid, dow, open_t, close_t in cur.fetchall():
            biz_hours.setdefault(bid, {})[dow] = (_to_time(open_t), _to_time(close_t))

        for eid, (bid, _) in emp_meta.items():
            open_days = sorted(biz_hours.get(bid, {}).keys())
            work_days = random.sample(open_days, min(5, len(open_days))) if open_days else []
            effective_shifts[eid] = {d: [biz_hours[bid][d]] for d in work_days}

    off_ranges = {
        eid: [(_to_date(s), _to_date(e)) for s, e in periods]
        for eid, periods in (time_off or {}).items()
    }

    active_customers = (
        customer_ids[:-N_DELETED_CUSTOMERS]
        if len(customer_ids) > N_DELETED_CUSTOMERS
        else list(customer_ids)
    )

    # Small pool of repeat customers per business so Q-08 (frequent cancellations/no-shows) has realistic hits.
    biz_repeat_pool = {
        bid: random.sample(active_customers, min(4, len(active_customers)))
        for bid in services
    }

    today = date.today()
    now = datetime.now()
    sql = (
        'INSERT INTO appointments '
        '(customer_id, employee_id, service_id, appointment_date, start_time, end_time, '
        'booked_price, status, created_at, updated_at) '
        'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)'
    )
    rows = []

    for eid, (bid, emp_active) in emp_meta.items():
        emp_skills = skills.get(eid, [])
        if not emp_skills:
            continue
        emp_shifts = effective_shifts.get(eid, {})
        if not emp_shifts:
            continue
        emp_off = off_ranges.get(eid, [])
        active_skills = [sid for sid in emp_skills if sid in svc_by_id and svc_by_id[sid]['active']]

        for offset in range(-HISTORY_DAYS, FUTURE_DAYS + 1):
            if offset == 0:
                continue
            appt_date = today + timedelta(days=offset)
            is_future = offset > 0

            if is_future and (not emp_active or not active_skills):
                continue
            if any(s <= appt_date <= e for s, e in emp_off):
                continue

            windows = emp_shifts.get(appt_date.weekday())
            if not windows:
                continue

            # Target ~4,000 appointments total across 100 employees over 194 days.
            day_prob = 0.35 if is_future else 0.22
            if random.random() > day_prob:
                continue

            usable_skills = active_skills if is_future else emp_skills
            sorted_windows = sorted(windows, key=lambda w: w[0])

            for win_start, win_end in sorted_windows:
                cursor_dt = datetime.combine(appt_date, win_start)
                win_end_dt = datetime.combine(appt_date, win_end)
                n_bookings = random.choices([1, 2], weights=[70, 30])[0]

                for _ in range(n_bookings):
                    cursor_dt += timedelta(minutes=random.randint(0, 12) * SLOT_MIN)
                    sid = random.choice(usable_skills)
                    svc = svc_by_id[sid]
                    slot_end_dt = cursor_dt + timedelta(minutes=svc['duration'])

                    if slot_end_dt > win_end_dt or slot_end_dt.date() != appt_date:
                        break
                    if slot_end_dt.time() <= cursor_dt.time():
                        break

                    if is_future:
                        status = 'confirmed'
                        cid = random.choice(active_customers)
                    else:
                        status = random.choices(
                            ['completed', 'cancelled', 'no_show'],
                            weights=[75, 15, 10],
                        )[0]
                        if status in ('cancelled', 'no_show') and offset >= -90 and random.random() < 0.40:
                            cid = random.choice(biz_repeat_pool[bid])
                        else:
                            cid = random.choice(customer_ids)

                    base_price = svc['price']
                    if not is_future and offset < -60 and random.random() < 0.20:
                        booked_price = max(10.0, round(base_price * random.uniform(0.80, 0.95), -1))
                    else:
                        booked_price = base_price

                    ideal_created = cursor_dt - timedelta(days=random.randint(1, 14))
                    latest_created = now - timedelta(minutes=random.randint(30, 600))
                    created_at = min(ideal_created, latest_created)

                    rows.append((
                        cid, eid, sid, appt_date,
                        cursor_dt.time(), slot_end_dt.time(),
                        booked_price, status, created_at, created_at,
                    ))

                    # Advance past slot_end_dt so the next booking never overlaps.
                    cursor_dt = slot_end_dt + timedelta(minutes=random.randint(1, 4) * SLOT_MIN)

    insert_many(cur, sql, rows)

    cur.execute("SELECT appointment_id, appointment_date FROM appointments WHERE status = 'completed'")
    completed = cur.fetchall()
    return completed


def seed_reviews(cur, completed):
    """At most one review per completed appointment (about 1,500 in total).

    Ratings weighted to 4-5, some without comment, about 40% with owner_reply
    and replied_at later than created_at.
    """
    if not completed:
        return

    chosen = random.sample(completed, min(1500, len(completed)))
    now = datetime.now()
    sql = (
        'INSERT INTO reviews '
        '(appointment_id, rating, comment, owner_reply, replied_at, created_at, updated_at) '
        'VALUES (%s, %s, %s, %s, %s, %s, %s)'
    )
    rows = []

    for aid, appt_date in chosen:
        rating = random.choices([1, 2, 3, 4, 5], weights=[4, 6, 12, 33, 45])[0]

        if random.random() < 0.20:
            comment = None
        elif rating >= 4:
            comment = random.choice(REVIEW_COMMENTS_HIGH)
        elif rating == 3:
            comment = random.choice(REVIEW_COMMENTS_MID)
        else:
            comment = random.choice(REVIEW_COMMENTS_LOW)

        appt_dt = datetime.combine(_to_date(appt_date), time(18, 0))
        created_at = appt_dt + timedelta(hours=random.randint(2, 168))
        if created_at > now - timedelta(hours=2):
            created_at = now - timedelta(hours=random.randint(2, 48))

        if random.random() < 0.40:
            owner_reply = random.choice(OWNER_REPLIES)
            replied_at = min(now, created_at + timedelta(hours=random.randint(1, 96)))
            updated_at = replied_at
        else:
            owner_reply = None
            replied_at = None
            updated_at = created_at

        rows.append((aid, rating, comment, owner_reply, replied_at, created_at, updated_at))

    insert_many(cur, sql, rows)


# ---------------------------------------------------------------- 13-14. queues, queue_entries (Kerem)
def seed_queues(cur, businesses, services, staff, hours, customer_ids):
    """Daily queues for QUEUE_BUSINESSES businesses over the last QUEUE_DAYS days, some for one service only.

    Entries: ticket_no from 1 in every queue, joined_at < called_at < served_at inside opening hours,
    never more entries than max_capacity, served_by an employee of the same business.
    """
    q_sql = (
        'INSERT INTO queues (business_id, service_id, queue_date, max_capacity, status, avg_service_min, created_at) '
        'VALUES (%s, %s, %s, %s, %s, %s, %s)'
    )
    e_sql = (
        'INSERT INTO queue_entries (queue_id, customer_id, ticket_no, status, joined_at, called_at, served_at, served_by) '
        'VALUES (%s, %s, %s, %s, %s, %s, %s, %s)'
    )

    eligible_businesses = [b for b in businesses if staff.get(b['id'])]
    selected = eligible_businesses[:QUEUE_BUSINESSES]
    active_customers = customer_ids[:-N_DELETED_CUSTOMERS] or customer_ids

    today = date.today()
    now = datetime.now()
    entry_rows = []

    for b in selected:
        bid = b['id']
        biz_staff = staff[bid]
        biz_services = [s for s in services.get(bid, []) if s['active']] or services.get(bid, [])

        # Collect QUEUE_DAYS open dates walking backwards from today (inclusive)
        open_dates = []
        offset = 0
        while len(open_dates) < QUEUE_DAYS and offset < QUEUE_DAYS * 2:
            qdate = today - timedelta(days=offset)
            span = hours.get(bid, {}).get(qdate.weekday())
            if span is not None:
                open_dates.append((qdate, span))
            offset += 1
        open_dates.reverse()

        for qdate, (open_t, close_t) in open_dates:
            is_today = (qdate == today)
            chosen_svc = random.choice(biz_services) if (biz_services and random.random() < 0.5) else None
            service_id = chosen_svc['id'] if chosen_svc else None
            avg_service_min = chosen_svc['duration'] if chosen_svc else random.choice([10, 15, 20, 25, 30])
            max_capacity = random.randint(25, 45)
            q_status = 'open' if is_today else 'closed'

            open_dt = datetime.combine(qdate, open_t)
            close_dt = datetime.combine(qdate, close_t)
            created_at = open_dt - timedelta(minutes=15)

            qid = insert_one(cur, q_sql, (bid, service_id, qdate, max_capacity, q_status, avg_service_min, created_at))

            # Around 15 entries per queue on average (~4,500 rows across 300 queues), never exceeding max_capacity
            n_entries = random.randint(10, min(20, max_capacity))
            open_minutes = max(60, int((close_dt - open_dt).total_seconds() // 60) - 30)

            if is_today:
                # Keep today's live entries in a realistic window so public display, Q-09, and call-next work immediately
                elapsed_min = int((now - open_dt).total_seconds() // 60)
                window_min = min(open_minutes, max(90, elapsed_min))
                arrival_offsets = sorted(random.randint(0, window_min) for _ in range(n_entries))
                served_cutoff = max(2, n_entries - random.randint(5, 8))
                called_idx = min(served_cutoff, n_entries - 1)
                cust_pool = active_customers
            else:
                # Weight arrivals slightly toward midday/afternoon so busiest-hours stats show clear peaks
                arrival_offsets = []
                for _ in range(n_entries):
                    if random.random() < 0.55:
                        # Peak band: 25% to 75% into the workday (roughly 11:00 - 16:30)
                        lo = int(open_minutes * 0.25)
                        hi = max(lo + 1, int(open_minutes * 0.75))
                        arrival_offsets.append(random.randint(lo, hi))
                    else:
                        arrival_offsets.append(random.randint(0, open_minutes))
                arrival_offsets.sort()
                cust_pool = customer_ids

            for idx, arr_min in enumerate(arrival_offsets):
                ticket_no = idx + 1
                cid = random.choice(cust_pool)
                joined_at = open_dt + timedelta(minutes=arr_min, seconds=random.randint(0, 59))

                if is_today:
                    if idx < called_idx:
                        status = random.choices(['served', 'no_show', 'left'], weights=[75, 13, 12])[0]
                    elif idx == called_idx:
                        status = 'called'
                    else:
                        status = 'waiting'
                else:
                    status = random.choices(['served', 'no_show', 'left'], weights=[78, 12, 10])[0]

                if status == 'served':
                    wait_min = random.randint(3, 35)
                    svc_min = random.randint(max(5, avg_service_min - 5), avg_service_min + 15)
                    called_at = joined_at + timedelta(minutes=wait_min, seconds=random.randint(1, 59))
                    served_at = called_at + timedelta(minutes=svc_min, seconds=random.randint(1, 59))
                    served_by = random.choice(biz_staff)
                elif status == 'called':
                    wait_min = random.randint(3, 25)
                    called_at = joined_at + timedelta(minutes=wait_min, seconds=random.randint(1, 59))
                    served_at = None
                    served_by = random.choice(biz_staff)
                elif status == 'no_show':
                    wait_min = random.randint(3, 30)
                    called_at = joined_at + timedelta(minutes=wait_min, seconds=random.randint(1, 59))
                    served_at = None
                    served_by = random.choice(biz_staff)
                else:
                    # 'waiting' or 'left'
                    called_at = None
                    served_at = None
                    served_by = None

                entry_rows.append((qid, cid, ticket_no, status, joined_at, called_at, served_at, served_by))

    insert_many(cur, e_sql, entry_rows)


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
        owners = seed_business_owners(cur, users['owner'])
        businesses = seed_businesses(cur, owners)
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
