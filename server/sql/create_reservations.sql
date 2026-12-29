-- יצירת טבלת reservations (בקשות שריון רכב) ב-Supabase עבור מערכת Car-HybRent
-- הערה ארכיטקטונית:
-- user_id מוגדר כ-INTEGER מול public.users(id), ואילו vehicle_id / pickup_branch_id / return_branch_id הם UUID.
-- הסטטוס ההתחלתי של בקשה חדשה הוא PENDING_COMPLETION (אינה חוסמת רכבים ואינה שריון מאושר).
-- הגישה לטבלה מתבצעת אך ורק דרך שרת FastAPI מאומת (service_role), וגישה ישירה מ-anon/authenticated חסומה באמצעות RLS.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.reservations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id INTEGER NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    vehicle_id UUID NOT NULL REFERENCES public.vehicles(id) ON DELETE RESTRICT,
    pickup_branch_id UUID NOT NULL REFERENCES public.branches(id) ON DELETE RESTRICT,
    return_branch_id UUID NOT NULL REFERENCES public.branches(id) ON DELETE RESTRICT,
    start_datetime TIMESTAMPTZ NOT NULL,
    end_datetime TIMESTAMPTZ NOT NULL,
    status VARCHAR(40) NOT NULL DEFAULT 'PENDING_COMPLETION' CHECK (
        status IN ('PENDING_COMPLETION', 'CONFIRMED', 'ACTIVE', 'CANCELLED', 'COMPLETED')
    ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_reservations_end_after_start CHECK (end_datetime > start_datetime)
);

-- אינדקס לשליפת בקשות השריון של משתמש מסוים מהחדש לישן
CREATE INDEX IF NOT EXISTS idx_reservations_user_created
    ON public.reservations(user_id, created_at DESC);

-- אינדקס לבדיקות חפיפת טווחי זמנים לרכב לפי סטטוס
CREATE INDEX IF NOT EXISTS idx_reservations_vehicle_status_dates
    ON public.reservations(vehicle_id, status, start_datetime, end_datetime);

-- הפעלת Row Level Security
ALTER TABLE public.reservations ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "reservations_service_role_all" ON public.reservations;

CREATE POLICY "reservations_service_role_all"
    ON public.reservations
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

REVOKE ALL ON TABLE public.reservations FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.reservations TO service_role;
