-- יצירת טבלת vehicle_categories ב-Supabase עבור מערכת Car-HybRent
-- הערה ארכיטקטונית:
-- מפתח ראשי מסוג UUID (בדומה לטבלת payment_methods ב-server/sql/).
-- הגישה לטבלה מתבצעת אך ורק דרך שרת FastAPI מאומת (service_role), וגישה ישירה מ-anon/authenticated חסומה באמצעות RLS.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.vehicle_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL UNIQUE CHECK (btrim(name) <> ''),
    rate_per_minute NUMERIC(10, 2) NOT NULL CHECK (rate_per_minute >= 0),
    rate_per_hour NUMERIC(10, 2) NOT NULL CHECK (rate_per_hour >= 0),
    max_daily_rate NUMERIC(10, 2) NOT NULL CHECK (max_daily_rate >= 0),
    rate_per_km NUMERIC(10, 2) NOT NULL CHECK (rate_per_km >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- עדכון אוטומטי של עמודת updated_at בכל עדכון שורה
CREATE OR REPLACE FUNCTION public.update_vehicle_categories_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_vehicle_categories_updated_at ON public.vehicle_categories;

CREATE TRIGGER trg_vehicle_categories_updated_at
    BEFORE UPDATE ON public.vehicle_categories
    FOR EACH ROW
    EXECUTE FUNCTION public.update_vehicle_categories_updated_at();

-- הפעלת Row Level Security
ALTER TABLE public.vehicle_categories ENABLE ROW LEVEL SECURITY;

-- הסרת מדיניות ישנה אם קיימת לצורך הרצה חוזרת בטוחה
DROP POLICY IF EXISTS "vehicle_categories_service_role_all" ON public.vehicle_categories;

-- הרשאה מלאה לשרת FastAPI (service_role) בלבד; ללא מדיניות פתוחה ל-anon/public כך שגישה ישירה מהדפדפן חסומה
CREATE POLICY "vehicle_categories_service_role_all"
    ON public.vehicle_categories
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

REVOKE ALL ON TABLE public.vehicle_categories FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.vehicle_categories TO service_role;
