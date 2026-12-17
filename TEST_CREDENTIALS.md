# BeeBooking – Test Kullanıcıları

Tüm seed hesaplarının şifresi: `Test1234!`

## Admin

| Alan     | Değer                  |
|----------|------------------------|
| E-posta  | `admin@beebooking.dev` |
| Şifre    | `Test1234!`            |
| Rol      | `admin`                |

## Business Owner (seed'den herhangi biri)

```sql
SELECT email, full_name FROM users WHERE role = 'owner' LIMIT 10;
```

| Alan    | Değer       |
|---------|-------------|
| Şifre   | `Test1234!` |
| Rol     | `owner`     |

## Customer (seed'den herhangi biri)

```sql
SELECT email, full_name FROM users WHERE role = 'customer' LIMIT 10;
```

| Alan    | Değer       |
|---------|-------------|
| Şifre   | `Test1234!` |
| Rol     | `customer`  |

## Seed Verisi Yükleme

```bash
# 1. Şemayı uygula
mysql -u smartqueue_app -p smartqueue < sql/schema.sql

# 2. Seed'i çalıştır
python -m Dataset_insert.faker_worker
```

Seed sonrası admin hesabını oluşturmak için:

```sql
-- Normal hesapla kayıt ol, sonra:
UPDATE users SET role = 'admin' WHERE email = 'admin@beebooking.dev';
```
