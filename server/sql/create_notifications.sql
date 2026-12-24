-- יצירת טבלת notifications ב-Supabase עבור מערכת Car-HybRent
-- הערה ארכיטקטונית:
-- טבלת users הקיימת משתמשת ב-id מסוג INTEGER (SERIAL) ולא ב-UUID של auth.users,
-- לכן user_id מוגדר כ-INTEGER עם Foreign Key לטבלת users(id).
-- שדה process_key מאפשר בעתיד תמיכה בתהליכי השכרה מרובים (כגון rental_id) ללא חסימת התראות מתהליכים נפרדים.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id INTEGER NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    type VARCHAR(50) NOT NULL CHECK (char_length(trim(type)) > 0),
    title VARCHAR(150) NOT NULL CHECK (char_length(trim(title)) > 0),
    message TEXT NOT NULL CHECK (char_length(trim(message)) > 0),
    action_path VARCHAR(150) DEFAULT NULL,
    process_key VARCHAR(100) DEFAULT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    read_at TIMESTAMPTZ DEFAULT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- אינדקס לשליפה מהירה של התראות פעילות ומונה התראות שלא נקראו לפי משתמש
CREATE INDEX IF NOT EXISTS idx_notifications_user_active_unread_created
    ON public.notifications(user_id, is_active, is_read, created_at DESC);

-- מניעת כפילות של התראה פעילה שלא נקראה מאותו סוג לאותו תהליך (process_key ריק ב-MVP, וניתן להרחבה ל-rental_id בעתיד)
CREATE UNIQUE INDEX IF NOT EXISTS idx_notifications_one_unread_per_process
    ON public.notifications(user_id, type, COALESCE(process_key, ''))
    WHERE is_read = FALSE AND is_active = TRUE;

-- הפעלת Row Level Security
ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "notifications_service_role_all" ON public.notifications;

-- הרשאה מלאה לשרת FastAPI (service_role) בלבד; גישה ישירה מהדפדפן חסומה
CREATE POLICY "notifications_service_role_all"
    ON public.notifications
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

REVOKE ALL ON TABLE public.notifications FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON TABLE public.notifications TO service_role;
