-- TSIS 1 PhoneBook server-side logic

CREATE OR REPLACE PROCEDURE add_phone(
    p_contact_name VARCHAR,
    p_phone VARCHAR,
    p_type VARCHAR
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_contact_id INTEGER;
BEGIN
    SELECT id INTO v_contact_id
    FROM contacts
    WHERE LOWER(name) = LOWER(TRIM(p_contact_name));

    IF v_contact_id IS NULL THEN
        RAISE EXCEPTION 'Contact "%" does not exist', p_contact_name;
    END IF;

    IF p_type NOT IN ('home', 'work', 'mobile') THEN
        RAISE EXCEPTION 'Phone type must be home, work, or mobile';
    END IF;

    INSERT INTO phones(contact_id, phone, type)
    VALUES (v_contact_id, TRIM(p_phone), p_type)
    ON CONFLICT (contact_id, phone)
    DO UPDATE SET type = EXCLUDED.type;
END;
$$;

CREATE OR REPLACE PROCEDURE move_to_group(
    p_contact_name VARCHAR,
    p_group_name VARCHAR
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_contact_id INTEGER;
    v_group_id INTEGER;
BEGIN
    SELECT id INTO v_contact_id
    FROM contacts
    WHERE LOWER(name) = LOWER(TRIM(p_contact_name));

    IF v_contact_id IS NULL THEN
        RAISE EXCEPTION 'Contact "%" does not exist', p_contact_name;
    END IF;

    INSERT INTO groups(name)
    VALUES (INITCAP(TRIM(p_group_name)))
    ON CONFLICT (name) DO NOTHING;

    SELECT id INTO v_group_id
    FROM groups
    WHERE LOWER(name) = LOWER(TRIM(p_group_name));

    UPDATE contacts
    SET group_id = v_group_id
    WHERE id = v_contact_id;
END;
$$;

CREATE OR REPLACE FUNCTION search_contacts(p_query TEXT)
RETURNS TABLE (
    id INTEGER,
    name VARCHAR,
    email VARCHAR,
    birthday DATE,
    group_name VARCHAR,
    phones TEXT,
    created_at TIMESTAMP
)
LANGUAGE plpgsql
AS $$
BEGIN
    RETURN QUERY
    SELECT
        c.id,
        c.name,
        c.email,
        c.birthday,
        g.name AS group_name,
        COALESCE(STRING_AGG(p.type || ': ' || p.phone, ', ' ORDER BY p.type, p.phone), '') AS phones,
        c.created_at
    FROM contacts c
    LEFT JOIN groups g ON g.id = c.group_id
    LEFT JOIN phones p ON p.contact_id = c.id
    WHERE
        COALESCE(p_query, '') = ''
        OR LOWER(c.name) LIKE '%' || LOWER(p_query) || '%'
        OR LOWER(COALESCE(c.email, '')) LIKE '%' || LOWER(p_query) || '%'
        OR LOWER(COALESCE(g.name, '')) LIKE '%' || LOWER(p_query) || '%'
        OR EXISTS (
            SELECT 1
            FROM phones p2
            WHERE p2.contact_id = c.id
              AND LOWER(p2.phone) LIKE '%' || LOWER(p_query) || '%'
        )
    GROUP BY c.id, c.name, c.email, c.birthday, g.name, c.created_at
    ORDER BY c.name;
END;
$$;

-- Pagination function used by the console next/prev loop.
CREATE OR REPLACE FUNCTION get_contacts_page(
    p_limit INTEGER,
    p_offset INTEGER,
    p_sort_by TEXT DEFAULT 'name',
    p_group TEXT DEFAULT NULL,
    p_query TEXT DEFAULT NULL
)
RETURNS TABLE (
    id INTEGER,
    name VARCHAR,
    email VARCHAR,
    birthday DATE,
    group_name VARCHAR,
    phones TEXT,
    created_at TIMESTAMP
)
LANGUAGE plpgsql
AS $$
BEGIN
    IF p_sort_by NOT IN ('name', 'birthday', 'created_at') THEN
        RAISE EXCEPTION 'Sort field must be name, birthday, or created_at';
    END IF;

    RETURN QUERY
    SELECT
        c.id,
        c.name,
        c.email,
        c.birthday,
        g.name AS group_name,
        COALESCE(STRING_AGG(p.type || ': ' || p.phone, ', ' ORDER BY p.type, p.phone), '') AS phones,
        c.created_at
    FROM contacts c
    LEFT JOIN groups g ON g.id = c.group_id
    LEFT JOIN phones p ON p.contact_id = c.id
    WHERE
        (p_group IS NULL OR p_group = '' OR LOWER(COALESCE(g.name, '')) = LOWER(p_group))
        AND (
            p_query IS NULL OR p_query = ''
            OR LOWER(c.name) LIKE '%' || LOWER(p_query) || '%'
            OR LOWER(COALESCE(c.email, '')) LIKE '%' || LOWER(p_query) || '%'
            OR LOWER(COALESCE(g.name, '')) LIKE '%' || LOWER(p_query) || '%'
            OR EXISTS (
                SELECT 1
                FROM phones p2
                WHERE p2.contact_id = c.id
                  AND LOWER(p2.phone) LIKE '%' || LOWER(p_query) || '%'
            )
        )
    GROUP BY c.id, c.name, c.email, c.birthday, g.name, c.created_at
    ORDER BY
        CASE WHEN p_sort_by = 'name' THEN c.name END ASC NULLS LAST,
        CASE WHEN p_sort_by = 'birthday' THEN c.birthday END ASC NULLS LAST,
        CASE WHEN p_sort_by = 'created_at' THEN c.created_at END ASC NULLS LAST,
        c.id ASC
    LIMIT p_limit OFFSET p_offset;
END;
$$;
