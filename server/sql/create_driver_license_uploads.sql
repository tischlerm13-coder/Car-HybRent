-- יצירת טבלת driver_license_uploads ב-Supabase עבור מערכת Car-HybRent (העלאת רישיון נהיגה)
-- הערה ארכיטקטונית:
-- 1. טבלת public.users הקיימת משתמשת ב-id מסוג INTEGER (SERIAL) ולא ב-UUID של auth.users,
--    לכן user_id מוגדר כ-INTEGER עם Foreign Key לטבלת public.users(id).
-- 2. הטבלה נקראת driver_license_uploads כדי לא להתנגש בענף feature/driver-license-verification.
-- 3. קשר של רשומה אחת לכל משתמש (UNIQUE על user_id): העלאה מחדש תחליף/תעדכן את הרשומה הקיימת.
-- 4. קבצי הרישיון נשמרים ב-Bucket פרטי בשם driver-licenses שנוצר ידנית ב-Supabase Storage
--    (מגבלת 5 MB, סוגי קבצים מותרים: image/jpeg, image/png, application/pdf).
-- 5. הגישה לטבלה מתבצעת אך ורק דרך שרת FastAPI מאומת (service_role), וגישה ישירה מ-anon/authenticated חסומה באמצעות RLS.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.driver_license_uploads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id INTEGER NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    storage_path TEXT NOT NULL CHECK (char_length(trim(storage_path)) > 0),
    original_filename VARCHAR(255) NOT NULL CHECK (char_length(trim(original_filename)) > 0),
    content_type VARCHAR(100) NOT NULL CHECK (
        content_type IN ('image/jpeg', 'image/png', 'application/pdf')
    ),
    file_size_bytes INTEGER NOT NULL CHECK (file_size_bytes > 0 AND file_size_bytes <= 5242880),
    status VARCHAR(30) NOT NULL DEFAULT 'pending_review' CHECK (
        status IN ('pending_review', 'approved', 'rejected')
    ),
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_driver_license_uploads_user_id UNIQUE (user_id),
    CONSTRAINT uq_driver_license_uploads_storage_path UNIQUE (storage_path)
);

-- עדכון אוטומטי של updated_at בכל UPDATE (החלפת קובץ או עדכון סטטוס)
CREATE OR REPLACE FUNCTION public.set_driver_license_uploads_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_driver_license_uploads_updated_at ON public.driver_license_uploads;
CREATE TRIGGER trg_driver_license_uploads_updated_at
    BEFORE UPDATE ON public.driver_license_uploads
    FOR EACH ROW
    EXECUTE FUNCTION public.set_driver_license_uploads_updated_at();

-- הפעלת Row Level Security
ALTER TABLE public.driver_license_uploads ENABLE ROW LEVEL SECURITY;

-- הסרת מדיניות ישנה אם קיימת לצורך הרצה חוזרת בטוחה
DROP POLICY IF EXISTS "driver_license_uploads_service_role_all" ON public.driver_license_uploads;

-- הרשאה מלאה לשרת FastAPI (service_role) בלבד; ללא מדיניות פתוחה ל-anon/authenticated
CREATE POLICY "driver_license_uploads_service_role_all"
    ON public.driver_license_uploads
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

-- חסימת גישה ישירה ל-anon ו-authenticated ומתן הרשאות מפורשות ל-service_role בלבד
-- (מכיוון ש-id הוא UUID עם gen_random_uuid(), אין sequence שיש צורך להעניק עליו הרשאות)
REVOKE ALL ON TABLE public.driver_license_uploads FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.driver_license_uploads TO service_role;
