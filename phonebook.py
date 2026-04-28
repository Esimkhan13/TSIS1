import csv
import json
from collections import defaultdict
from pathlib import Path

import psycopg2
from psycopg2.extras import RealDictCursor

from connect import get_connection

BASE_DIR = Path(__file__).resolve().parent
VALID_PHONE_TYPES = {"home", "work", "mobile"}
VALID_SORT_FIELDS = {"1": "name", "2": "birthday", "3": "created_at"}


def run_sql_file(filename: str) -> None:
    path = BASE_DIR / filename
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(path.read_text(encoding="utf-8"))
    print(f"OK: {filename} executed")


def setup_database() -> None:
    run_sql_file("schema.sql")
    run_sql_file("procedures.sql")
    print("Database is ready.\n")


def ask(prompt: str, required: bool = False) -> str:
    while True:
        value = input(prompt).strip()
        if value or not required:
            return value
        print("This field is required.")


def normalize_group(group_name: str) -> str:
    return group_name.strip().title() if group_name.strip() else "Other"


def normalize_phone_type(phone_type: str) -> str:
    phone_type = phone_type.strip().lower() or "mobile"
    if phone_type not in VALID_PHONE_TYPES:
        raise ValueError("Phone type must be one of: home, work, mobile")
    return phone_type


def parse_phones(value):
    """Accept JSON-style list or simple semicolon string: mobile:+7701;home:8727."""
    if not value:
        return []
    if isinstance(value, list):
        result = []
        for item in value:
            if isinstance(item, dict) and item.get("phone"):
                result.append({"phone": str(item["phone"]).strip(), "type": normalize_phone_type(str(item.get("type", "mobile")))})
        return result

    result = []
    for part in str(value).split(";"):
        part = part.strip()
        if not part:
            continue
        if ":" in part:
            phone_type, phone = part.split(":", 1)
        else:
            phone_type, phone = "mobile", part
        result.append({"phone": phone.strip(), "type": normalize_phone_type(phone_type)})
    return result


def get_or_create_group(cur, group_name: str) -> int:
    group_name = normalize_group(group_name)
    cur.execute(
        """
        INSERT INTO groups(name)
        VALUES (%s)
        ON CONFLICT (name) DO NOTHING
        RETURNING id;
        """,
        (group_name,),
    )
    row = cur.fetchone()
    if row:
        return row[0]

    cur.execute("SELECT id FROM groups WHERE LOWER(name) = LOWER(%s);", (group_name,))
    return cur.fetchone()[0]


def find_contact_by_name(cur, name: str):
    cur.execute("SELECT id, name FROM contacts WHERE LOWER(name) = LOWER(%s);", (name.strip(),))
    return cur.fetchone()


def save_contact(name: str, email: str, birthday: str, group_name: str, phones: list, overwrite: bool = False) -> None:
    name = name.strip()
    if not name:
        raise ValueError("Name is required")

    birthday = birthday.strip() or None
    email = email.strip() or None
    group_id = None

    with get_connection() as conn:
        with conn.cursor() as cur:
            group_id = get_or_create_group(cur, group_name)
            existing = find_contact_by_name(cur, name)

            if existing and not overwrite:
                raise ValueError(f'Contact "{name}" already exists')

            if existing and overwrite:
                contact_id = existing[0]
                cur.execute(
                    """
                    UPDATE contacts
                    SET email = %s, birthday = %s, group_id = %s
                    WHERE id = %s;
                    """,
                    (email, birthday, group_id, contact_id),
                )
                cur.execute("DELETE FROM phones WHERE contact_id = %s;", (contact_id,))
            else:
                cur.execute(
                    """
                    INSERT INTO contacts(name, email, birthday, group_id)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (name, email, birthday, group_id),
                )
                contact_id = cur.fetchone()[0]

            for item in phones:
                phone = str(item.get("phone", "")).strip()
                if not phone:
                    continue
                phone_type = normalize_phone_type(str(item.get("type", "mobile")))
                cur.execute(
                    """
                    INSERT INTO phones(contact_id, phone, type)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (contact_id, phone)
                    DO UPDATE SET type = EXCLUDED.type;
                    """,
                    (contact_id, phone, phone_type),
                )


def print_contacts(rows) -> None:
    if not rows:
        print("No contacts found.\n")
        return

    print("-" * 120)
    print(f"{'ID':<4} {'Name':<20} {'Email':<25} {'Birthday':<12} {'Group':<12} Phones")
    print("-" * 120)
    for row in rows:
        print(
            f"{row[0]:<4} "
            f"{str(row[1] or ''):<20} "
            f"{str(row[2] or ''):<25} "
            f"{str(row[3] or ''):<12} "
            f"{str(row[4] or ''):<12} "
            f"{row[5] or ''}"
        )
    print("-" * 120 + "\n")


def choose_sort_field() -> str:
    print("Sort by:")
    print("1. name")
    print("2. birthday")
    print("3. date added")
    choice = ask("Choose: ") or "1"
    return VALID_SORT_FIELDS.get(choice, "name")


def paginated_contacts(group_name: str = None, query: str = None, email_only: bool = False) -> None:
    sort_by = choose_sort_field()
    page_size_text = ask("Page size [5]: ") or "5"
    page_size = int(page_size_text) if page_size_text.isdigit() and int(page_size_text) > 0 else 5
    offset = 0

    while True:
        with get_connection() as conn:
            with conn.cursor() as cur:
                if email_only:
                    cur.execute(
                        """
                        SELECT c.id, c.name, c.email, c.birthday, g.name AS group_name,
                               COALESCE(STRING_AGG(p.type || ': ' || p.phone, ', ' ORDER BY p.type, p.phone), '') AS phones,
                               c.created_at
                        FROM contacts c
                        LEFT JOIN groups g ON g.id = c.group_id
                        LEFT JOIN phones p ON p.contact_id = c.id
                        WHERE LOWER(COALESCE(c.email, '')) LIKE '%' || LOWER(%s) || '%'
                        GROUP BY c.id, c.name, c.email, c.birthday, g.name, c.created_at
                        ORDER BY
                            CASE WHEN %s = 'name' THEN c.name END ASC NULLS LAST,
                            CASE WHEN %s = 'birthday' THEN c.birthday END ASC NULLS LAST,
                            CASE WHEN %s = 'created_at' THEN c.created_at END ASC NULLS LAST,
                            c.id ASC
                        LIMIT %s OFFSET %s;
                        """,
                        (query, sort_by, sort_by, sort_by, page_size, offset),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM get_contacts_page(%s, %s, %s, %s, %s);",
                        (page_size, offset, sort_by, group_name, query),
                    )
                rows = cur.fetchall()

        page_number = offset // page_size + 1
        print(f"\nPage {page_number}")
        print_contacts(rows)
        command = ask("next / prev / quit [n/p/q]: ").lower()
        if command in {"n", "next"}:
            if len(rows) < page_size:
                print("This is the last page.\n")
            else:
                offset += page_size
        elif command in {"p", "prev"}:
            offset = max(0, offset - page_size)
        elif command in {"q", "quit", ""}:
            break
        else:
            print("Unknown command.")


def add_contact_console() -> None:
    print("\nAdd contact")
    name = ask("Name: ", required=True)
    email = ask("Email: ")
    birthday = ask("Birthday YYYY-MM-DD: ")
    group = ask("Group [Other]: ") or "Other"
    phones = []

    while True:
        phone = ask("Phone number (blank to stop): ")
        if not phone:
            break
        phone_type = ask("Type home/work/mobile [mobile]: ") or "mobile"
        phones.append({"phone": phone, "type": normalize_phone_type(phone_type)})

    try:
        save_contact(name, email, birthday, group, phones, overwrite=False)
        print("Contact added.\n")
    except ValueError as exc:
        print(f"Error: {exc}\n")
    except psycopg2.Error as exc:
        print(f"Database error: {exc}\n")


def add_phone_console() -> None:
    print("\nAdd phone to existing contact")
    name = ask("Contact name: ", required=True)
    phone = ask("New phone: ", required=True)
    phone_type = normalize_phone_type(ask("Type home/work/mobile [mobile]: ") or "mobile")

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("CALL add_phone(%s, %s, %s);", (name, phone, phone_type))
        print("Phone added.\n")
    except psycopg2.Error as exc:
        print(f"Database error: {exc}\n")


def move_to_group_console() -> None:
    print("\nMove contact to group")
    name = ask("Contact name: ", required=True)
    group = ask("Target group: ", required=True)
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("CALL move_to_group(%s, %s);", (name, group))
        print("Contact moved.\n")
    except psycopg2.Error as exc:
        print(f"Database error: {exc}\n")


def search_all_console() -> None:
    query = ask("Search name/email/group/phone: ", required=True)
    paginated_contacts(query=query)


def search_email_console() -> None:
    query = ask("Search email contains: ", required=True)
    paginated_contacts(query=query, email_only=True)


def filter_group_console() -> None:
    group = ask("Group name: ", required=True)
    paginated_contacts(group_name=group)


def export_json(filename: str = "contacts_export.json") -> None:
    output_path = BASE_DIR / filename
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT
                    c.name,
                    c.email,
                    c.birthday::TEXT AS birthday,
                    COALESCE(g.name, 'Other') AS "group",
                    COALESCE(
                        JSON_AGG(
                            JSON_BUILD_OBJECT('phone', p.phone, 'type', p.type)
                            ORDER BY p.type, p.phone
                        ) FILTER (WHERE p.id IS NOT NULL),
                        '[]'
                    ) AS phones,
                    c.created_at::TEXT AS created_at
                FROM contacts c
                LEFT JOIN groups g ON g.id = c.group_id
                LEFT JOIN phones p ON p.contact_id = c.id
                GROUP BY c.id, c.name, c.email, c.birthday, g.name, c.created_at
                ORDER BY c.name;
                """
            )
            data = cur.fetchall()

    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=4), encoding="utf-8")
    print(f"Exported to {output_path}\n")


def import_json(filename: str) -> None:
    input_path = Path(filename)
    if not input_path.is_absolute():
        input_path = BASE_DIR / filename

    data = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("JSON file must contain a list of contacts")

    inserted = skipped = overwritten = 0
    for item in data:
        name = str(item.get("name", "")).strip()
        if not name:
            skipped += 1
            continue

        with get_connection() as conn:
            with conn.cursor() as cur:
                exists = find_contact_by_name(cur, name)

        overwrite = False
        if exists:
            answer = ask(f'Contact "{name}" already exists. skip or overwrite? [s/o]: ').lower()
            if answer in {"o", "overwrite"}:
                overwrite = True
                overwritten += 1
            else:
                skipped += 1
                continue

        phones = parse_phones(item.get("phones", []))
        save_contact(
            name=name,
            email=str(item.get("email") or ""),
            birthday=str(item.get("birthday") or ""),
            group_name=str(item.get("group") or "Other"),
            phones=phones,
            overwrite=overwrite,
        )
        inserted += 1

    print(f"JSON import finished. Inserted: {inserted}, overwritten: {overwritten}, skipped: {skipped}\n")


def import_csv(filename: str) -> None:
    input_path = Path(filename)
    if not input_path.is_absolute():
        input_path = BASE_DIR / filename

    grouped = defaultdict(lambda: {"email": "", "birthday": "", "group": "Other", "phones": []})

    with input_path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        required = {"name", "email", "birthday", "group", "phone", "type"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"CSV is missing columns: {', '.join(sorted(missing))}")

        for row in reader:
            name = (row.get("name") or "").strip()
            if not name:
                continue
            grouped[name]["email"] = row.get("email") or grouped[name]["email"]
            grouped[name]["birthday"] = row.get("birthday") or grouped[name]["birthday"]
            grouped[name]["group"] = row.get("group") or grouped[name]["group"]
            phone = (row.get("phone") or "").strip()
            if phone:
                grouped[name]["phones"].append({"phone": phone, "type": normalize_phone_type(row.get("type") or "mobile")})

    inserted = skipped = overwritten = 0
    for name, item in grouped.items():
        with get_connection() as conn:
            with conn.cursor() as cur:
                exists = find_contact_by_name(cur, name)

        overwrite = False
        if exists:
            answer = ask(f'Contact "{name}" already exists. skip or overwrite? [s/o]: ').lower()
            if answer in {"o", "overwrite"}:
                overwrite = True
                overwritten += 1
            else:
                skipped += 1
                continue

        save_contact(
            name=name,
            email=item["email"],
            birthday=item["birthday"],
            group_name=item["group"],
            phones=item["phones"],
            overwrite=overwrite,
        )
        inserted += 1

    print(f"CSV import finished. Inserted: {inserted}, overwritten: {overwritten}, skipped: {skipped}\n")


def import_json_console() -> None:
    filename = ask("JSON filename [contacts_export.json]: ") or "contacts_export.json"
    try:
        import_json(filename)
    except Exception as exc:
        print(f"Import error: {exc}\n")


def import_csv_console() -> None:
    filename = ask("CSV filename [contacts.csv]: ") or "contacts.csv"
    try:
        import_csv(filename)
    except Exception as exc:
        print(f"Import error: {exc}\n")


def delete_contact_console() -> None:
    name = ask("Contact name to delete: ", required=True)
    confirm = ask(f'Delete "{name}"? yes/no: ').lower()
    if confirm != "yes":
        print("Cancelled.\n")
        return
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM contacts WHERE LOWER(name) = LOWER(%s);", (name,))
            print(f"Deleted rows: {cur.rowcount}\n")


def show_menu() -> None:
    print("========== TSIS 1 PHONEBOOK ==========")
    print("1. Initialize / update database schema")
    print("2. Add contact")
    print("3. Show contacts with pagination")
    print("4. Filter by group")
    print("5. Search all fields")
    print("6. Search by email")
    print("7. Add phone using stored procedure")
    print("8. Move contact to group using stored procedure")
    print("9. Export to JSON")
    print("10. Import from JSON")
    print("11. Import from CSV")
    print("12. Delete contact")
    print("0. Exit")


def main() -> None:
    while True:
        show_menu()
        choice = ask("Choose option: ")
        try:
            if choice == "1":
                setup_database()
            elif choice == "2":
                add_contact_console()
            elif choice == "3":
                paginated_contacts()
            elif choice == "4":
                filter_group_console()
            elif choice == "5":
                search_all_console()
            elif choice == "6":
                search_email_console()
            elif choice == "7":
                add_phone_console()
            elif choice == "8":
                move_to_group_console()
            elif choice == "9":
                export_json()
            elif choice == "10":
                import_json_console()
            elif choice == "11":
                import_csv_console()
            elif choice == "12":
                delete_contact_console()
            elif choice == "0":
                print("Bye!")
                break
            else:
                print("Unknown option.\n")
        except psycopg2.OperationalError as exc:
            print("Cannot connect to PostgreSQL.")
            print("Check config.py: DB_NAME, DB_USER, DB_PASSWORD, host and port.")
            print(f"Details: {exc}\n")
        except Exception as exc:
            print(f"Error: {exc}\n")


if __name__ == "__main__":
    main()
