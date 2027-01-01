-- עדכון מגבלת CHECK של עמודת scenario בטבלת public.driver_licenses
-- לתמיכה בתרחישי אימות של רישיון שהועלה (OCR מאושר והזנה/תיקון ידני)
-- ללא מחיקה או שינוי של נתונים קיימים.

DO $$
DECLARE
    constraint_record RECORD;
BEGIN
    FOR constraint_record IN
        SELECT conname
        FROM pg_constraint
        WHERE conrelid = 'public.driver_licenses'::regclass
          AND contype = 'c'
          AND pg_get_constraintdef(oid) ILIKE '%scenario%'
    LOOP
        EXECUTE format(
            'ALTER TABLE public.driver_licenses DROP CONSTRAINT %I',
            constraint_record.conname
        );
    END LOOP;
END $$;

ALTER TABLE public.driver_licenses
    ADD CONSTRAINT driver_licenses_scenario_check
    CHECK (
        scenario IN (
            'VALID_SAMPLE',
            'EXPIRED_SAMPLE',
            'UPLOADED_CONFIRMED',
            'MANUAL_CONFIRMED'
        )
    );
