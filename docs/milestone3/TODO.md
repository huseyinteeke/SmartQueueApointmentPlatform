# BeeBooking – Milestone 3 TODO
**Deadline: 11 Aralık 2026**  
**Proje:** BBF302E · Smart Queue & Appointment Platform  
**Repo:** https://github.com/huseyinteeke/SmartQueueApointmentPlatform

---

## Ekip Görev Dağılımı

| Üye | FR Sorumluluğu | Durum |
|-----|----------------|-------|
| Hüseyin Teke | FR-01 to FR-07 (auth, users, businesses, admin) | Kısmen tamam |
| Efe Karan Hacımustafaoğlu | FR-08 to FR-14 (service catalog) | Tamam |
| Daniel Ikeoluwa Akosile | FR-15 to FR-21 (employees, schedules) | Python tamam |
| Yunus Kaan Öztürk | FR-22 to FR-28 (appointments, reviews) | Python eksik |
| Kerem Kavun | FR-29 to FR-35 (queues) | Tamam |

---

## 1 · Hüseyin Teke (FR-01 → FR-07)

### ✅ Tamamlanan
- [x] FR-04 · Businesses: CREATE, READ (search/detail), UPDATE, DELETE (soft) → `app/businesses.py`
- [x] FR-05 · Business hours: 7-row INSERT on create, UPDATE per day → `app/businesses.py`
- [x] FR-06 · Business search by city + category → `/businesses/`
- [x] FR-03 · Kullanıcı profil güncelleme + soft-delete → `app/users.py` (edit, delete routes)
- [x] Q-01 · Top-rated businesses sorgusu Flask'a entegre edildi → `/businesses/top-rated`
- [x] `app/templates/businesses/top_rated.html` oluşturuldu

### 🔴 Yapılacaklar
- [ ] **FR-01 · Register** – kullanıcı kaydı (Guest → Customer veya Owner); `users` + `business_owners` INSERT  
  _İstendiğinde eklenecek. Şimdilik bekletiliyor._
- [ ] **FR-02 · Login / Logout** – Flask session tabanlı; `password_hash` kontrolü + role redirect  
  _İstendiğinde eklenecek._
- [ ] **FR-07 · Admin paneli**
  - [ ] Kullanıcı listesi + rol değiştirme + deactivate → `app/users.py` (edit route zaten var, rol değişimi eksik)
  - [ ] Business deactivate → `businesses.py` (is_active=FALSE zaten var)
  - [ ] Q-02 platform statistics sayfası → `app/admin.py` oluşturulacak  
        SQL hazır: `sql/queries/q02_platform_statistics.sql`
- [ ] `app/templates/users/edit.html` – profil düzenleme formu (template yok)
- [ ] `app/templates/users/list.html` ve `detail.html` → zaten oluşturuldu, kontrol et

### 📌 Q-02 Platform Statistics
- Sorgu hazır (`sql/queries/q02_platform_statistics.sql`)
- `app/admin.py` blueprint oluşturulacak: `/admin/stats` route
- Template: basit sayaç kartları + tablo (Bootstrap cards)

---

## 2 · Efe Karan Hacımustafaoğlu (FR-08 → FR-14)

### ✅ Tamamlanan
- [x] FR-08 · Service CRUD (create/edit/safe delete) → `app/services.py`, `sql/crud/services.sql`
- [x] FR-09 · Service categories CRUD → `app/services.py`, `sql/crud/service_categories.sql`
- [x] FR-10 · Service deactivate / activate (`is_active` toggle + safe delete fallback) → `app/services.py`
- [x] FR-11 · Employee-service assignment (same-business check) → `app/services.py`, `sql/crud/employee_services.sql`
- [x] FR-12 · Service listeleme + filtreleme & sıralama (category, max price, max duration, sort) → `app/services.py`
- [x] FR-13 · Service detail sayfası (service average rating, review count, active employees & ratings) → `app/services.py`
- [x] FR-14 · Service report (Q-03 bookings & revenue + Q-04 unbooked active services in last 30 days) → `app/services.py`, `sql/queries/q03_service_revenue_report.sql`, `sql/queries/q04_unbooked_services.sql`
- [x] Template'ler: `app/templates/services/` (6 template: `list`, `detail`, `create`, `edit`, `categories`, `report`) + `businesses/detail.html` owner bağlantıları
- [x] Auth & RBAC (`@roles_required("owner", "admin")` ve business ownership kontrolleri)
- [x] Milestone 3 raporu (`docs/milestone3/BBF302E_Milestone3_BeeBooking.tex`) Efe bölümleri tamamlandı

### 🔴 Yapılacaklar (Milestone 4)
- [ ] NFR-04 (< 1 s listeleme gecikmesi benchmark'ı) ve NFR-06 (Chrome/Firefox/Edge + 360 px mobil uyumluluk doğrulaması)
- [ ] Final UI polish ve demo hazırlığı

---

## 3 · Daniel Ikeoluwa Akosile (FR-15 → FR-21)

### ✅ Tamamlanan
- [x] FR-15 · Employee create (users + employees INSERT transaction) → `app/employees.py`
- [x] FR-16 · Employee edit title + deactivate → `app/employees.py`
- [x] FR-17 · Weekly schedule CRUD + overlap check → `app/employees.py`
- [x] FR-18 · Time-off CRUD + conflict check → `app/employees.py`
- [x] SQL: `sql/crud/employees.sql`, `employee_schedules.sql`, `employee_time_off.sql`

### 🔴 Yapılacaklar
- [ ] **FR-19 · Employee-service listesi** – booking sırasında hangi employee'ların servisi yapabildiğini göster  
  `app/employees.py`'a veya `services.py`'a yeni route
- [ ] **FR-20 · Employee haftalık schedule görüntüleme** – employee kendi schedule'ını görür  
  `app/employees.py schedule()` route zaten var; template kontrol edilecek
- [ ] **FR-21 · Employee performance summary** – completed/no-show/avg rating date range  
  SQL mevcut: `sql/queries/q05_employee_performance.sql`  
  Flask route eksik: `app/employee_reports.py` dosyası var, içerik kontrol edilecek
- [ ] Template'ler: `employees/create.html`, `employees/manage.html`, `employees/schedule.html`, `employees/time_off.html`  
  _Silindi, yeniden yazılacak_

---

## 4 · Yunus Kaan Öztürk (FR-22 → FR-28)

### ✅ Tamamlanan
- [x] SQL: `sql/crud/appointments.sql` – C/R/U (soft cancel) + transaction + FOR UPDATE lock
- [x] SQL: `sql/crud/reviews.sql` – hazır mı? Kontrol et

### 🔴 Yapılacaklar
- [ ] **`app/appointments.py` blueprint oluştur**
  - [ ] FR-22 · Book appointment → GET available slots + POST INSERT (transaction)
  - [ ] FR-23 · Reschedule / cancel appointment (≥ 2 saat önce)
  - [ ] FR-24 · Status update (confirmed → completed / no_show / cancelled) – owner/employee
  - [ ] FR-25 · Owner appointment schedule (daily/weekly list, filter by employee/service/status)
  - [ ] FR-26 · Customer appointment history (filter by status/date/business)
- [ ] **`app/reviews.py` blueprint oluştur** (veya appointments içine ekle)
  - [ ] FR-27 · Customer: write/edit/delete review (1–5 yıldız, sadece completed appointment)
  - [ ] FR-28 · Owner: reply to review
- [ ] **Seed data eksik** – `Dataset_insert/faker_worker.py`
  - [ ] `seed_appointments()` fonksiyonu boş → doldurulacak (geçmiş 180 gün + gelecek 14 gün)
  - [ ] `seed_reviews()` fonksiyonu boş → doldurulacak (tamamlanmış appointment'lara yorum)
  - [ ] Seed data olmadan Q-01 top-rated sonuç döndürmez!

### Q-07 Kullanılabilir Zaman Slotları
- SQL mevcut: `sql/queries/q07_available_time_slots.sql`
- FR-22 booking sayfasında kullanılacak

---

## 5 · Kerem Kavun (FR-29 → FR-35)

### ✅ Tamamlanan
- [x] FR-29 · Queue CRUD (create/update/close/delete) → `app/queues.py`
- [x] FR-30 · Queue join (ticket numarası, FOR UPDATE transaction) → `app/queues.py`
- [x] FR-31 · Queue position + estimated wait → `app/queues.py` (`ticket_status` route)
- [x] FR-32 · Leave queue → `app/queues.py`
- [x] FR-33 · Employee call next + mark served/no-show → `app/queues.py`
- [x] FR-34 · Public queue display → `app/queues.py`
- [x] FR-35 · Queue statistics (avg wait, served count, busiest hours) → `app/queues.py`
- [x] SQL: `sql/crud/queues.sql`, `queue_entries.sql`
- [x] Q-09, Q-10 sorgular Flask'a entegre
- [x] Template'ler: `app/templates/queues/` (7 template: `index`, `display`, `ticket`, `my_tickets`, `manage`, `desk`, `stats`)
- [x] NFR-14 · Public display ve ticket sayfaları 10 saniyede bir otomatik yenileniyor
- [x] Auth & RBAC (`app/auth.py` ile `@login_required`, `@roles_required`, ownership & privacy NFR-01/NFR-03 kontrolleri)

### 🔴 Yapılacaklar (Milestone 4)
- [ ] NFR-13 / NFR-15 yük & performans doğrulaması ve final demo hazırlığı

---

## 6 · Ortak / Genel Görevler

### Seed Data
- [ ] `seed_appointments()` yaz → `Dataset_insert/faker_worker.py`
- [ ] `seed_reviews()` yaz → `Dataset_insert/faker_worker.py`
- [ ] Seed çalıştırıldıktan sonra Q-01 test edilecek (top_rated sayfasında sonuç görünmeli)

### Complex Queries – Flask Entegrasyonu
| ID | Sorgu | Durum |
|----|-------|-------|
| Q-01 | Top-rated businesses | ✅ Entegre (`/businesses/top-rated`) |
| Q-02 | Platform statistics | ❌ `app/admin.py` yok |
| Q-03 | Bookings & revenue per service | ✅ `services.py service_report` |
| Q-04 | Unbooked active services (30d) | ✅ `services.py service_report` |
| Q-05 | Employee performance | ❌ `app/employee_reports.py` kontrol et |
| Q-06 | Employees above business avg | ❌ Entegre edilmedi |
| Q-07 | Available time slots | ❌ FR-22 booking sayfasında kullanılacak |
| Q-08 | Frequent cancellations | ❌ Entegre edilmedi |
| Q-09 | Queue position + wait | ✅ `queues.py ticket_status` |
| Q-10 | Queue statistics | ✅ `queues.py statistics` |
| Q-11 | Owner reply rate | ❌ Entegre edilmedi |

### Non-Functional Requirements
- [ ] NFR-01 · Login gerektiren sayfalar redirect yapmalı (FR-01/02 yapıldıktan sonra)
- [ ] NFR-02 · Parameterized queries – tüm dosyalarda %s kullanılıyor ✅
- [ ] NFR-04 · Listeleme sayfaları < 1 saniye (seed data sonrası test)
- [ ] NFR-08 · Schedule overlap check → `employees.py`'da var ✅
- [ ] NFR-10 · Appointment double-booking → `appointments.sql` FOR UPDATE ✅ (Python'a eklenecek)
- [ ] NFR-13 · Unique ticket number → `queues.py` FOR UPDATE ✅
- [x] NFR-14 · Queue public display & ticket status 10s auto-refresh → `app/templates/queues/display.html`, `ticket.html` ✅

---

## 7 · Milestone 3 Teslim Öncesi Kontrol Listesi

- [ ] Her FR için en az bir çalışan route var
- [ ] Her tablo için CRUD SQL `sql/crud/` altında mevcut
  - [x] `services.sql` (Efe)
  - [x] `service_categories.sql` (Efe)
  - [x] `employee_services.sql` (Efe)
  - [ ] `reviews.sql` (Yunus – kontrol)
- [ ] Her üyenin en az bir complex query'si Flask'a entegre
- [ ] Seed data çalışıyor; DB'de gerçekçi veri var
- [ ] Tüm sayfalar Chrome/Firefox'ta açılıyor (hata yok)
- [ ] `git pull` yapıldı, branch conflict yok
- [ ] GitHub repo güncel

---

## Referans

| Kaynak | Konum |
|--------|-------|
| Milestone 1 (FR tablosu) | `docs/milestone1/BBF302E_Milestone1_Proposal_BeeBooking.pdf` |
| Milestone 2 (ER + şema) | `docs/milestone2/BBF302E_Milestone2_BeeBooking.pdf` |
| DB şeması | `sql/schema.sql` |
| Seed generator | `Dataset_insert/faker_worker.py` |
| Complex queries | `sql/queries/q0*.sql` |
| CRUD SQL | `sql/crud/*.sql` |
