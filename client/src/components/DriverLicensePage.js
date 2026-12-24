import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import AppHeader from './AppHeader';
import { verifyDriverLicense } from '../services/driverLicenseService';

const DEMO_SCENARIOS = [
  {
    id: 'VALID_SAMPLE',
    title: 'רישיון נהיגה בתוקף',
    description: 'הדמיית בדיקה עבור רישיון נהיגה שתאריך תפוגתו תקף.',
    buttonLabel: 'בדיקת רישיון בתוקף',
  },
  {
    id: 'EXPIRED_SAMPLE',
    title: 'רישיון נהיגה פג תוקף',
    description: 'הדמיית בדיקה עבור רישיון נהיגה שתאריך תפוגתו חלף.',
    buttonLabel: 'בדיקת רישיון פג תוקף',
  },
];

function formatServerDate(isoDate) {
  if (!isoDate || typeof isoDate !== 'string') return '—';
  const parts = isoDate.split('-');
  if (parts.length !== 3) return isoDate;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

/**
 * מסך בדיקת תוקף רישיון נהיגה (תרחישי הדגמה).
 * אינו מחשב תוקף בצד הלקוח — כל תוצאה מוצגת אך ורק לפי תשובת השרת.
 */
function DriverLicensePage({ userEmail, authToken, onLogout }) {
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [activeScenario, setActiveScenario] = useState(null);
  const [result, setResult] = useState(null);
  const [errorMessage, setErrorMessage] = useState('');

  const handleVerifyScenario = async (scenarioId) => {
    if (isSubmitting) return;

    setIsSubmitting(true);
    setActiveScenario(scenarioId);
    setErrorMessage('');
    setResult(null);

    try {
      const data = await verifyDriverLicense(authToken, scenarioId);

      // אימות קפדני שהתשובה מהשרת עקבית לפני הצגה למשתמש
      const isValidShape = data.status === 'VALID' && data.can_proceed === true;
      const isExpiredShape = data.status === 'EXPIRED' && data.can_proceed === false;

      if (!isValidShape && !isExpiredShape) {
        setErrorMessage('התקבלה תשובה לא עקבית מהשרת. לא ניתן לאשר את תוקף הרישיון.');
        return;
      }

      setResult(data);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setErrorMessage(err.message || 'אירעה שגיאה בבדיקת רישיון הנהיגה');
    } finally {
      setIsSubmitting(false);
      setActiveScenario(null);
    }
  };

  const isValidResult = Boolean(result && result.status === 'VALID' && result.can_proceed === true);
  const isExpiredResult = Boolean(result && result.status === 'EXPIRED' && result.can_proceed === false);

  return (
    <div className="app-shell">
      <AppHeader userEmail={userEmail} onLogout={onLogout} />

      <main className="page-container page-container--narrow">
        <div className="back-bar">
          <Link to="/" className="btn btn-ghost">
            <span aria-hidden="true">→</span>
            חזרה למרכז השירות
          </Link>
        </div>

        <section className="page-hero">
          <h1 className="page-hero__title">בדיקת רישיון נהיגה</h1>
          <p className="page-hero__subtitle">
            בדיקה ראשונית של תוקף תאריך הרישיון לפני המשך תהליך הזמנת והשכרת רכב.
          </p>
        </section>

        <div className="alert alert--info" role="note">
          <span>
            לתשומת לבך: מסך זה מדמה בדיקת תאריך תפוגה בלבד באמצעות תרחישים מוגדרים מראש ואינו מאמת רישיון נהיגה אמיתי.
          </span>
        </div>

        <section className="surface-card" aria-label="בחירת תרחיש לבדיקת רישיון נהיגה">
          <h2 className="surface-card__title">בחר תרחיש בדיקה</h2>
          <p className="hub-card__desc" style={{ marginBottom: 18 }}>
            לחיצה על אחד מהתרחישים תשלח בקשת אימות לשרת ותציג את תוצאת הבדיקה שהוחזרה.
          </p>

          <div className="license-options">
            {DEMO_SCENARIOS.map((option) => {
              const isCurrentLoading = isSubmitting && activeScenario === option.id;
              return (
                <div key={option.id} className="license-option">
                  <div>
                    <h3 className="license-option__title">{option.title}</h3>
                    <p className="license-option__desc">{option.description}</p>
                  </div>

                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => handleVerifyScenario(option.id)}
                    disabled={isSubmitting}
                  >
                    {isCurrentLoading ? (
                      <>
                        <span className="spinner" aria-hidden="true" />
                        בודק תוקף...
                      </>
                    ) : (
                      option.buttonLabel
                    )}
                  </button>
                </div>
              );
            })}
          </div>

          {isSubmitting && (
            <div className="license-loading" aria-live="polite">
              <span className="spinner" aria-hidden="true" />
              <span>מבצע בדיקת תוקף מול השרת...</span>
            </div>
          )}
        </section>

        {errorMessage && (
          <div className="alert alert--error" role="alert">
            <span>{errorMessage}</span>
          </div>
        )}

        {isValidResult && (
          <section className="surface-card" aria-live="polite" aria-label="תוצאת בדיקת רישיון נהיגה">
            <div className="alert alert--success" role="status" style={{ marginBottom: 16 }}>
              <div>
                <strong>רישיון הנהיגה בתוקף — ניתן להמשיך בתהליך ההשכרה</strong>
                {result.message && <p style={{ margin: '6px 0 0' }}>{result.message}</p>}
              </div>
            </div>

            <dl className="license-result-meta">
              <div className="license-result-meta__row">
                <dt>סטטוס שהתקבל מהשרת</dt>
                <dd>{result.status}</dd>
              </div>
              <div className="license-result-meta__row">
                <dt>תאריך תפוגה שנבדק</dt>
                <dd dir="ltr">{formatServerDate(result.expiry_date)}</dd>
              </div>
              <div className="license-result-meta__row">
                <dt>אישור להמשך תהליך</dt>
                <dd>ניתן להמשיך</dd>
              </div>
            </dl>
          </section>
        )}

        {isExpiredResult && (
          <section className="surface-card" aria-live="polite" aria-label="תוצאת בדיקת רישיון נהיגה">
            <div className="alert alert--warning" role="alert" style={{ marginBottom: 16 }}>
              <div>
                <strong>רישיון הנהיגה פג תוקף — לא ניתן להמשיך בתהליך ההשכרה</strong>
                {result.message && <p style={{ margin: '6px 0 0' }}>{result.message}</p>}
              </div>
            </div>

            <dl className="license-result-meta">
              <div className="license-result-meta__row">
                <dt>סטטוס שהתקבל מהשרת</dt>
                <dd>{result.status}</dd>
              </div>
              <div className="license-result-meta__row">
                <dt>תאריך תפוגה שנבדק</dt>
                <dd dir="ltr">{formatServerDate(result.expiry_date)}</dd>
              </div>
              <div className="license-result-meta__row">
                <dt>אישור להמשך תהליך</dt>
                <dd>לא ניתן להמשיך</dd>
              </div>
            </dl>
          </section>
        )}
      </main>
    </div>
  );
}

export default DriverLicensePage;
