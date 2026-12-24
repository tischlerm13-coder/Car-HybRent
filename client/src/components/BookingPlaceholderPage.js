import React from 'react';
import { Link } from 'react-router-dom';
import AppHeader from './AppHeader';

/**
 * דף מעבר זמני עבור הנתיב /book-car עד למימוש מלא של מערכת הזמנת הרכבים.
 */
function BookingPlaceholderPage({ userEmail, onLogout }) {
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
          <h1 className="page-hero__title">הזמנת רכב</h1>
          <p className="page-hero__subtitle">השלב הבא בתהליך ההשכרה</p>
        </section>

        <section className="surface-card">
          <div className="empty-state" style={{ marginBottom: 18 }}>
            <p className="empty-state__title">מערכת הזמנת הרכבים נמצאת כעת בפיתוח</p>
            <p className="empty-state__desc">
              שלב זה יאפשר בעתיד בחירת רכב, תאריכי השכרה והשלמת הזמנה. בינתיים ניתן לחזור לדף הבית ולהשתמש בשירותים הזמינים.
            </p>
          </div>

          <Link to="/" className="btn btn-primary">
            חזרה לדף הבית
          </Link>
        </section>
      </main>
    </div>
  );
}

export default BookingPlaceholderPage;
