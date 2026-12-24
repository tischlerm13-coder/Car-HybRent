-- מיגרציה עבור מסדי נתונים קיימים ב-Supabase:
-- הוספת עמודת is_active לטבלת notifications ועדכון האינדקסים בלי למחוק רשומות קיימות.

ALTER TABLE public.notifications
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;

-- עדכון האינדקס החלקי כך שימנע כפילויות רק בין התראות פעילות שלא נקראו
DROP INDEX IF EXISTS public.idx_notifications_one_unread_per_process;

CREATE UNIQUE INDEX IF NOT EXISTS idx_notifications_one_unread_per_process
    ON public.notifications(user_id, type, COALESCE(process_key, ''))
    WHERE is_read = FALSE AND is_active = TRUE;

-- אינדקס מותאם לשליפת התראות פעילות ומונה התראות שלא נקראו לפי משתמש
DROP INDEX IF EXISTS public.idx_notifications_user_unread_created;

CREATE INDEX IF NOT EXISTS idx_notifications_user_active_unread_created
    ON public.notifications(user_id, is_active, is_read, created_at DESC);
