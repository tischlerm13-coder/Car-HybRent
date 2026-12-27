-- יצירת טבלת vehicles ב-Supabase עבור מערכת Car-HybRent (משימה #140 / User Story #79)
-- הערה ארכיטקטונית:
-- מפתח ראשי מסוג UUID (בדומה לטבלאות payment_methods ו-vehicle_categories ב-server/sql/).
-- category_id מפנה אל public.vehicle_categories(id) עם ON DELETE RESTRICT למניעת מחיקת קטגוריה עם רכבים משויכים
-- (תואם לטיפול בשגיאת מפתח זר 23503 ב-server/routes/vehicle_categories.py).
-- לוחית הרישוי (license_plate) נשמרת כספרות בלבד (7 או 8 ספרות) כדי למנוע כפילויות בין פורמטים עם/בלי מקפים.
-- הערכים של rental_model:
--   free_floating = השכרת רחוב בלבד | station_based = תחנה קבועה בלבד | hybrid = היברידי
-- הגישה לטבלה מתבצעת אך ורק דרך שרת FastAPI מאומת (service_role), וגישה ישירה מ-anon/authenticated חסומה באמצעות RLS.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.vehicles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    license_plate TEXT NOT NULL UNIQUE CHECK (license_plate ~ '^[0-9]{7,8}$'),
    make TEXT NOT NULL CHECK (char_length(btrim(make)) > 0),
    model TEXT NOT NULL CHECK (char_length(btrim(model)) > 0),
    year INTEGER NOT NULL CHECK (year >= 1990 AND year <= 2100),
    category_id UUID NOT NULL REFERENCES public.vehicle_categories(id) ON DELETE RESTRICT,
    propulsion_type TEXT NOT NULL CHECK (
        propulsion_type IN ('gasoline', 'diesel', 'hybrid', 'plug_in_hybrid', 'electric')
    ),
    rental_model TEXT NOT NULL CHECK (
        rental_model IN ('free_floating', 'station_based', 'hybrid')
    ),
    status TEXT NOT NULL DEFAULT 'preparing' CHECK (
        status IN ('preparing', 'available', 'rented', 'maintenance', 'inactive')
    ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- אינדקס לשליפה מהירה ובדיקת שיוך לפי קטגוריית רכב (ללא אינדקס כפול על license_plate שכבר מאונדקס דרך UNIQUE)
CREATE INDEX IF NOT EXISTS idx_vehicles_category_id
    ON public.vehicles(category_id);

-- אינדקס לסינון מהיר של רכבים לפי סטטוס תפעולי
CREATE INDEX IF NOT EXISTS idx_vehicles_status
    ON public.vehicles(status);

-- עדכון אוטומטי של עמודת updated_at בכל עדכון שורה (תואם למוסכמה ב-create_vehicle_categories.sql)
CREATE OR REPLACE FUNCTION public.update_vehicles_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_vehicles_updated_at ON public.vehicles;

CREATE TRIGGER trg_vehicles_updated_at
    BEFORE UPDATE ON public.vehicles
    FOR EACH ROW
    EXECUTE FUNCTION public.update_vehicles_updated_at();

-- הפעלת Row Level Security
ALTER TABLE public.vehicles ENABLE ROW LEVEL SECURITY;

-- הסרת מדיניות ישנה אם קיימת לצורך הרצה חוזרת בטוחה
DROP POLICY IF EXISTS "vehicles_service_role_all" ON public.vehicles;

-- הרשאה מלאה לשרת FastAPI (service_role) בלבד; ללא מדיניות פתוחה ל-anon/public כך שגישה ישירה מהדפדפן חסומה
CREATE POLICY "vehicles_service_role_all"
    ON public.vehicles
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

REVOKE ALL ON TABLE public.vehicles FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.vehicles TO service_role;

-- בדיקת אימות (אופציונלי — להרצה ידנית ב-Supabase SQL Editor לאחר יצירת הטבלה):
-- SELECT column_name, data_type, is_nullable, column_default
-- FROM information_schema.columns
-- WHERE table_schema = 'public' AND table_name = 'vehicles'
-- ORDER BY ordinal_position;
