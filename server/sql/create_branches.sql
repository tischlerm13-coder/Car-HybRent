-- יצירת טבלת branches (סניפים) ב-Supabase עבור מערכת Car-HybRent
-- הערה ארכיטקטונית:
-- מפתח ראשי מסוג UUID (תואם לשאר טבלאות המערכת).
-- הגישה לטבלה מתבצעת אך ורק דרך שרת FastAPI מאומת (service_role), וגישה ישירה מ-anon/authenticated חסומה באמצעות RLS.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.branches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL CHECK (char_length(btrim(name)) > 0),
    address TEXT NOT NULL CHECK (char_length(btrim(address)) > 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- אינדקס לשליפה מהירה של סניפים פעילים ממוינים לפי שם
CREATE INDEX IF NOT EXISTS idx_branches_is_active_name
    ON public.branches(is_active, name);

-- הפעלת Row Level Security
ALTER TABLE public.branches ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "branches_service_role_all" ON public.branches;

CREATE POLICY "branches_service_role_all"
    ON public.branches
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

REVOKE ALL ON TABLE public.branches FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.branches TO service_role;
