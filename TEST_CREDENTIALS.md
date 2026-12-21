# BeeBooking test accounts

These accounts are created by the seed script and exist only in the local sample database.
**Password of every account: `Test1234!`**

| Role | E-mail | Notes |
|---|---|---|
| Admin | `admin@beebooking.test` | Created by the seed script |
| Business owner | `owner1@beebooking.test`, `owner2@beebooking.test`, ... | Each owner sees only their own businesses |
| Employee | `employee1@beebooking.test`, `employee2@beebooking.test`, ... | Each employee works at one business |
| Customer | `customer1@beebooking.test`, `customer2@beebooking.test`, ... | |

To find the owner and the employees of one business (example: business 1):

```sql
SELECT u.email, u.role
FROM businesses b
JOIN business_owners bo ON bo.owner_id = b.owner_id
JOIN users u ON u.user_id = bo.user_id
WHERE b.business_id = 1
UNION ALL
SELECT u.email, u.role
FROM employees e
JOIN users u ON u.user_id = e.user_id
WHERE e.business_id = 1 AND e.is_active = TRUE;
```

## Loading the sample data

`schema.sql` drops and recreates all tables, and `--reset` deletes all existing rows, so existing data is lost.

```powershell
Get-Content sql/schema.sql | mysql -u smartqueue_app -p smartqueue
python -m Dataset_insert.faker_worker --reset
```
