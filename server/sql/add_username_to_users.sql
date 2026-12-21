-- הוספת עמודת username לטבלת public.users ב-Supabase עבור מערכת Car-HybRent
-- הקובץ אידימפוטנטי וניתן להרצה חוזרת בבטחה ב-Supabase SQL Editor.
-- העמודה מוגדרת כ-NULLABLE כדי לשמור על תאימות אחורה למשתמשים קיימים שנרשמו לפני הוספת שם המשתמש,
-- בעוד שהשרת מחייב שם משתמש תקין וייחודי לכל הרשמה חדשה.

ALTER TABLE public.users
    ADD COLUMN IF NOT EXISTS username VARCHAR(30);

-- אכיפת תקינות בסיסית של שם המשתמש ברמת בסיס הנתונים (כאשר הערך אינו NULL)
ALTER TABLE public.users
    DROP CONSTRAINT IF EXISTS chk_users_username_valid;

ALTER TABLE public.users
    ADD CONSTRAINT chk_users_username_valid
    CHECK (
        username IS NULL
        OR (
            char_length(trim(username)) BETWEEN 3 AND 30
            AND username = trim(username)
            AND username !~ '\s'
        )
    );

-- הבטחת ייחודיות שם משתמש ללא תלות באותיות גדולות/קטנות (case-insensitive)
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_lower_unique
    ON public.users (LOWER(username))
    WHERE username IS NOT NULL;
