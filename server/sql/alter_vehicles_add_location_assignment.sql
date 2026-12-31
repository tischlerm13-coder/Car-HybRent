-- הרחבת טבלת public.vehicles בעמודות שיוך מיקום (תחנת אם ואזור פעילות עירוני) — Task #157 / US #81
-- דרישות מוקדמות: יש להריץ לפני קובץ זה את create_branches.sql, create_activity_zones.sql ו-create_vehicles.sql.
-- הסקריפט אידמפוטנטי ואינו חוסם רשומות קיימות עם ערכי NULL.
-- ON DELETE RESTRICT מונע מחיקת סניף או אזור פעילות כל עוד משויכים אליו רכבים.

ALTER TABLE public.vehicles
    ADD COLUMN IF NOT EXISTS home_branch_id UUID NULL
        REFERENCES public.branches(id) ON DELETE RESTRICT;

ALTER TABLE public.vehicles
    ADD COLUMN IF NOT EXISTS activity_zone_id UUID NULL
        REFERENCES public.activity_zones(id) ON DELETE RESTRICT;

-- אינדקסים לשליפה וסינון מהיר לפי תחנת אם או אזור פעילות
CREATE INDEX IF NOT EXISTS idx_vehicles_home_branch_id
    ON public.vehicles(home_branch_id);

CREATE INDEX IF NOT EXISTS idx_vehicles_activity_zone_id
    ON public.vehicles(activity_zone_id);

-- אילוץ CHECK אידמפוטנטי להתאמת שיוך המיקום ל-rental_model מבלי לחסום רשומות קיימות עם NULL:
--   station_based -> activity_zone_id חייב להיות NULL (home_branch_id יכול להיות NULL לפני שיוך)
--   free_floating -> home_branch_id חייב להיות NULL (activity_zone_id יכול להיות NULL לפני שיוך)
--   hybrid        -> מותר לשייך גם home_branch_id וגם activity_zone_id יחד (או NULL לפני שיוך)
ALTER TABLE public.vehicles
    DROP CONSTRAINT IF EXISTS chk_vehicles_location_assignment_by_rental_model;

ALTER TABLE public.vehicles
    ADD CONSTRAINT chk_vehicles_location_assignment_by_rental_model
    CHECK (
        (rental_model = 'station_based' AND activity_zone_id IS NULL)
        OR (rental_model = 'free_floating' AND home_branch_id IS NULL)
        OR (rental_model = 'hybrid')
    );

-- בדיקת אימות (אופציונלי — להרצה ידנית ב-Supabase SQL Editor):
-- SELECT column_name, data_type, is_nullable
-- FROM information_schema.columns
-- WHERE table_schema = 'public'
--   AND table_name = 'vehicles'
--   AND column_name IN ('home_branch_id', 'activity_zone_id');
