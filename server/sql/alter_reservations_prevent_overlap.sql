-- מניעת הזמנות כפולות וחפיפת זמנים ברמת מסד הנתונים (PostgreSQL / Supabase) — Task #159 (US #113)
-- הערות חשובות:
-- 1. בטבלת public.reservations הסטטוסים הקיימים הם:
--      PENDING_COMPLETION, CONFIRMED, ACTIVE, CANCELLED, COMPLETED
--    בהתאם ל-server/services/reservation_availability_service.py:
--      סטטוסים חוסמים = CONFIRMED, ACTIVE
--      סטטוסים לא חוסמים = PENDING_COMPLETION, CANCELLED, COMPLETED
-- 2. הטווח הוא חצי-פתוח '[)' (start_datetime כולל, end_datetime לא כולל), כך שהזמנה שמסתיימת
--    בדיוק כשהבאה מתחילה (existing_end = requested_start) מותרת ואינה נחשבת חפיפה.
-- 3. הסקריפט אידמפוטנטי: ניתן להריץ אותו יותר מפעם אחת ללא שגיאה.

-- בדיקת קדם אופציונלית (מומלץ להריץ לפני הוספת האילוץ כדי לוודא שאין כפילויות קיימות ב-DB):
-- SELECT a.id AS res_a, b.id AS res_b, a.vehicle_id, a.start_datetime, a.end_datetime, b.start_datetime, b.end_datetime
-- FROM public.reservations a
-- JOIN public.reservations b
--   ON a.vehicle_id = b.vehicle_id
--  AND a.id < b.id
--  AND a.status IN ('CONFIRMED', 'ACTIVE')
--  AND b.status IN ('CONFIRMED', 'ACTIVE')
--  AND tstzrange(a.start_datetime, a.end_datetime, '[)') && tstzrange(b.start_datetime, b.end_datetime, '[)');

-- נדרש כדי להשתמש באופרטור = על UUID יחד עם אופרטור && על tstzrange בתוך אילוץ GiST
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- אינדקס מסייע לשאילתות חיפוש חפיפה לפי רכב, סטטוס וטווח זמנים (אידמפוטנטי)
CREATE INDEX IF NOT EXISTS idx_reservations_vehicle_status_dates
    ON public.reservations(vehicle_id, status, start_datetime, end_datetime);

-- אילוץ EXCLUDE USING gist המונע חפיפת זמנים לאותו רכב גם תחת בקשות מקבילות (Race Conditions)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'excl_reservations_no_overlap_blocking'
          AND conrelid = 'public.reservations'::regclass
    ) THEN
        ALTER TABLE public.reservations
            ADD CONSTRAINT excl_reservations_no_overlap_blocking
            EXCLUDE USING gist (
                vehicle_id WITH =,
                tstzrange(start_datetime, end_datetime, '[)') WITH &&
            )
            WHERE (status IN ('CONFIRMED', 'ACTIVE'));
    END IF;
END;
$$;

-- בדיקת אימות אופציונלית לאחר ההרצה:
-- SELECT conname, contype, pg_get_constraintdef(oid)
-- FROM pg_constraint
-- WHERE conrelid = 'public.reservations'::regclass
--   AND conname = 'excl_reservations_no_overlap_blocking';
