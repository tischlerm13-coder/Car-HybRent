-- יצירת טבלת activity_zones (אזורי פעילות עירוניים / Geofence) ב-Supabase עבור מערכת Car-HybRent (Task #157 / US #81)
-- הערה ארכיטקטונית:
-- מפתח ראשי מסוג UUID (תואם לטבלת branches ושאר טבלאות המערכת).
-- הגישה לטבלה מתבצעת אך ורק דרך שרת FastAPI מאומת (service_role), וגישה ישירה מ-anon/authenticated חסומה באמצעות RLS.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.activity_zones (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL CHECK (char_length(btrim(name)) > 0),
    city TEXT NOT NULL CHECK (char_length(btrim(city)) > 0),
    description TEXT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- אינדקס לשליפה מהירה של אזורי פעילות פעילים ממוינים לפי עיר ושם
CREATE INDEX IF NOT EXISTS idx_activity_zones_is_active_city_name
    ON public.activity_zones(is_active, city, name);

-- הפעלת Row Level Security
ALTER TABLE public.activity_zones ENABLE ROW LEVEL SECURITY;

-- הסרת מדיניות ישנה אם קיימת לצורך הרצה חוזרת בטוחה
DROP POLICY IF EXISTS "activity_zones_service_role_all" ON public.activity_zones;

-- הרשאה מלאה לשרת FastAPI (service_role) בלבד; ללא מדיניות פתוחה ל-anon/public כך שגישה ישירה מהדפדפן חסומה
CREATE POLICY "activity_zones_service_role_all"
    ON public.activity_zones
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

REVOKE ALL ON TABLE public.activity_zones FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.activity_zones TO service_role;
