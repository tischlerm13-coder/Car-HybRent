-- יצירת טבלת driver_licenses ב-Supabase עבור מערכת Car-HybRent
-- הערה ארכיטקטונית:
-- טבלת users הקיימת משתמשת ב-id מסוג INTEGER (SERIAL) ולא ב-UUID של auth.users,
-- לכן user_id מוגדר כ-INTEGER עם Foreign Key לטבלת users(id).
-- כל בדיקת תוקף נשמרת כרשומה חדשה לצורך שמירת היסטוריית בדיקות (ללא דריסת בדיקות קודמות).
-- בדיקה זו מיועדת לאימות תאריך תפוגה במצב הדגמה בלבד ואינה מאמתת את אמיתות הרישיון.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.driver_licenses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id INTEGER NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    scenario VARCHAR(30) NOT NULL CHECK (scenario IN ('VALID_SAMPLE', 'EXPIRED_SAMPLE')),
    expiry_date DATE NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (status IN ('VALID', 'EXPIRED')),
    can_proceed BOOLEAN NOT NULL,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- אינדקס לשליפה מהירה של היסטוריית בדיקות לפי משתמש מהחדש לישן
CREATE INDEX IF NOT EXISTS idx_driver_licenses_user_checked_at
    ON public.driver_licenses(user_id, checked_at DESC);

-- הפעלת Row Level Security
ALTER TABLE public.driver_licenses ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "driver_licenses_service_role_all" ON public.driver_licenses;

-- הרשאה מלאה לשרת FastAPI (service_role) בלבד; גישה ישירה מהדפדפן חסומה
CREATE POLICY "driver_licenses_service_role_all"
    ON public.driver_licenses
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

REVOKE ALL ON TABLE public.driver_licenses FROM anon, authenticated;
GRANT SELECT, INSERT ON TABLE public.driver_licenses TO service_role;
