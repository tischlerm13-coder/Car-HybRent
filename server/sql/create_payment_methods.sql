-- יצירת טבלת payment_methods ב-Supabase עבור מערכת Car-HybRent
-- הערה ארכיטקטונית:
-- טבלת users הקיימת משתמשת ב-id מסוג INTEGER (SERIAL) ולא ב-UUID של auth.users,
-- לכן user_id מוגדר כ-INTEGER עם Foreign Key לטבלת users(id).
-- הגישה לטבלה מתבצעת אך ורק דרך שרת FastAPI מאומת (service_role), וגישה ישירה מ-anon חסומה באמצעות RLS.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.payment_methods (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id INTEGER NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    card_last_four VARCHAR(4) NOT NULL CHECK (card_last_four ~ '^[0-9]{4}$'),
    card_brand VARCHAR(50) NOT NULL CHECK (char_length(trim(card_brand)) > 0),
    expiry_month SMALLINT NOT NULL CHECK (expiry_month BETWEEN 1 AND 12),
    expiry_year SMALLINT NOT NULL CHECK (expiry_year BETWEEN 2000 AND 2100),
    provider_token TEXT DEFAULT NULL,
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- אינדקס לשליפה מהירה של אמצעי התשלום לפי משתמש
CREATE INDEX IF NOT EXISTS idx_payment_methods_user_id
    ON public.payment_methods(user_id);

-- הבטחת אמצעי תשלום מועדף אחד לכל היותר לכל משתמש
CREATE UNIQUE INDEX IF NOT EXISTS idx_payment_methods_one_default_per_user
    ON public.payment_methods(user_id)
    WHERE is_default = TRUE;

-- הפעלת Row Level Security
ALTER TABLE public.payment_methods ENABLE ROW LEVEL SECURITY;

-- הסרת מדיניות ישנה אם קיימת לצורך הרצה חוזרת בטוחה
DROP POLICY IF EXISTS "payment_methods_service_role_all" ON public.payment_methods;

-- הרשאה מלאה לשרת FastAPI (service_role) בלבד; ללא מדיניות פתוחה ל-anon/public כך שגישה ישירה מהדפדפן חסומה
CREATE POLICY "payment_methods_service_role_all"
    ON public.payment_methods
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

REVOKE ALL ON TABLE public.payment_methods FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.payment_methods TO service_role;
