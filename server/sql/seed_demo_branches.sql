-- נתוני הדגמה ראשוניים לטבלת public.branches (אינם סניפים אמיתיים).
-- הסקריפט אידמפוטנטי: אינו יוצר כפילויות אם מריצים אותו יותר מפעם אחת.

INSERT INTO public.branches (name, address, is_active)
SELECT v.name, v.address, v.is_active
FROM (
    VALUES
        ('סניף הדגמה – תל אביב מרכז', 'רחוב אבן גבירול 100, תל אביב (נתוני הדגמה)', TRUE),
        ('סניף הדגמה – חיפה חוף הכרמל', 'שדרות פלי"ם 20, חיפה (נתוני הדגמה)', TRUE),
        ('סניף הדגמה – ירושלים תחנה מרכזית', 'רחוב יפו 224, ירושלים (נתוני הדגמה)', TRUE),
        ('סניף הדגמה – באר שבע (לא פעיל)', 'שדרות רגר 50, באר שבע (נתוני הדגמה)', FALSE)
) AS v(name, address, is_active)
WHERE NOT EXISTS (
    SELECT 1
    FROM public.branches b
    WHERE b.name = v.name
);
