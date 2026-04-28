# TSIS 1: PhoneBook — Extended Contact Management

Бұл жоба Practice 7–8 жоқ болса да толық жұмыс істейтін нұсқа ретінде жасалды. PostgreSQL + psycopg2 қолданылады.

## Project structure

```text
TSIS1/
├── phonebook.py
├── config.py
├── connect.py
├── schema.sql
├── procedures.sql
├── contacts.csv
└── README.md
```

## Орнату

1. PostgreSQL ішінде база жаса:

```sql
CREATE DATABASE phonebook_db;
```

2. Python кітапханасын орнат:

```bash
pip install psycopg2-binary
```

3. `config.py` ішіндегі парольді өз PostgreSQL пароліңе ауыстыр:

```python
DB_NAME = "phonebook_db"
DB_USER = "postgres"
DB_PASSWORD = "your_password"
```

4. Бағдарламаны іске қос:

```bash
python phonebook.py
```

5. Menu ішінен `1. Initialize / update database schema` таңда. Бұл `schema.sql` және `procedures.sql` файлдарын іске қосады.

## Menu мүмкіндіктері

- Contact қосу: name, email, birthday, group, бірнеше phone.
- Group бойынша filter.
- Email бойынша partial search.
- Name / birthday / date added бойынша sort.
- Pagination: next / prev / quit.
- JSON export және import.
- CSV import: жаңа field-термен жұмыс істейді.
- Stored procedure:
  - `add_phone(p_contact_name, p_phone, p_type)`
  - `move_to_group(p_contact_name, p_group_name)`
- Function:
  - `search_contacts(p_query)` name, email, group, phones бойынша іздейді.

## CSV форматы

```csv
name,email,birthday,group,phone,type
Aruzhan,aruzhan@gmail.com,2004-05-12,Friend,+77011234567,mobile
Aruzhan,aruzhan@gmail.com,2004-05-12,Friend,87271234567,home
```

Бір contact-та бірнеше phone болса, CSV-де бірнеше row жазуға болады.

## JSON форматы

```json
[
  {
    "name": "Aruzhan",
    "email": "aruzhan@gmail.com",
    "birthday": "2004-05-12",
    "group": "Friend",
    "phones": [
      {"phone": "+77011234567", "type": "mobile"},
      {"phone": "87271234567", "type": "home"}
    ]
  }
]
```

## GitHub commit үлгісі

```bash
git init
git add .
git commit -m "Create extended phonebook schema"
git commit -m "Add PL/pgSQL procedures and search function"
git commit -m "Implement console filters pagination and JSON CSV import export"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/TSIS1.git
git push -u origin main
```
