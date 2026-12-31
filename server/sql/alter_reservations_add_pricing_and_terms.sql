-- הוספת עמודות פירוט תמחור ואישור תנאים לטבלת public.reservations (AB#161 / US #71)
-- הסקריפט אידמפוטנטי וניתן להריץ אותו יותר מפעם אחת ללא שגיאה.

ALTER TABLE public.reservations
    ADD COLUMN IF NOT EXISTS pricing_breakdown JSONB;

ALTER TABLE public.reservations
    ADD COLUMN IF NOT EXISTS estimated_total NUMERIC(10, 2);

ALTER TABLE public.reservations
    ADD COLUMN IF NOT EXISTS terms_accepted BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE public.reservations
    ADD COLUMN IF NOT EXISTS terms_accepted_at TIMESTAMPTZ;

-- אילוץ CHECK אידמפוטנטי לוודא שסכום ההערכה אינו שלילי
ALTER TABLE public.reservations
    DROP CONSTRAINT IF EXISTS chk_reservations_estimated_total_non_negative;

ALTER TABLE public.reservations
    ADD CONSTRAINT chk_reservations_estimated_total_non_negative
    CHECK (estimated_total IS NULL OR estimated_total >= 0);

-- בדיקת אימות אופציונלית לאחר ההרצה:
-- SELECT column_name, data_type, is_nullable, column_default
-- FROM information_schema.columns
-- WHERE table_schema = 'public'
--   AND table_name = 'reservations'
--   AND column_name IN ('pricing_breakdown', 'estimated_total', 'terms_accepted', 'terms_accepted_at')
-- ORDER BY ordinal_position;
