import React from 'react';
import { Link } from 'react-router-dom';
import AppHeader from './AppHeader';
import NotificationCenter from './NotificationCenter';

/**
 * רשימת הפיצ'רים המוצגים במרכז הניווט.
 * להוספת פיצ'ר חדש בעתיד מספיק להוסיף אובייקט חדש למערך זה ולחבר נתיב תואם ב-App.js.
 */
const HUB_FEATURES = [
  {
    id: 'payment-methods',
    title: 'עדכון פרטי תשלום',
    description: 'צפייה באמצעי התשלום השמור בחשבון ועדכון כרטיס אשראי להשכרות עתידיות.',
    route: '/payment-methods',
    status: 'active',
    icon: (
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <rect x="2" y="5" width="20" height="14" rx="2" />
        <line x1="2" y1="10" x2="22" y2="10" />
      </svg>
    ),
  },
  // TODO: להגביל הצגה/גישה לכרטיסיית ניהול התעריפים לתפקיד מנהל (Admin) כשמערכת RBAC תמומש
  {
    id: 'vehicle-categories',
    title: 'ניהול קטגוריות ותעריפים',
    description: 'צפייה, הוספה, עדכון ומחיקה של קטגוריות רכב ותעריפי בסיס.',
    route: '/vehicle-categories',
    status: 'active',
    icon: (
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <line x1="12" y1="1" x2="12" y2="23" />
        <path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6" />
      </svg>
    ),
  },
  // TODO: להגביל הצגה/גישה לכרטיסיית ניהול הצי לתפקיד מנהל (Admin) כשמערכת RBAC תמומש
  {
    id: 'vehicles',
    title: 'ניהול צי וקליטת רכב',
    description: 'קליטת רכבים חדשים למערכת, שיוך לקטגוריות תעריפים ומעקב אחר סטטוס הצי.',
    route: '/vehicles',
    status: 'active',
    icon: (
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M14 16H9m10 0h3v-3.15a1 1 0 0 0-.84-.99L16 11l-2.7-3.6a1 1 0 0 0-.8-.4H5.24a2 2 0 0 0-1.8 1.1l-.8 1.63A6 6 0 0 0 2 12.42V16h2" />
        <circle cx="6.5" cy="16.5" r="2.5" />
        <circle cx="16.5" cy="16.5" r="2.5" />
      </svg>
    ),
  },
  {
    id: 'driver-license',
    title: 'בדיקת רישיון נהיגה',
    description: 'בדיקת תוקף תאריך רישיון הנהיגה לפני המשך תהליך הזמנת רכב.',
    route: '/driver-license',
    status: 'active',
    icon: (
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <rect x="2" y="4" width="20" height="16" rx="2" />
        <circle cx="8" cy="11" r="2" />
        <path d="M5.5 16a3.5 3.5 0 0 1 5 0" />
        <line x1="14" y1="10" x2="19" y2="10" />
        <line x1="14" y1="14" x2="18" y2="14" />
      </svg>
    ),
  },
  {
    id: 'driver-license-upload',
    title: 'העלאת רישיון נהיגה',
    description: 'העלאת צילום או PDF של רישיון הנהיגה, צפייה בסטטוס האימות והחלפת הקובץ בעת הצורך.',
    route: '/driver-license-upload',
    status: 'active',
    icon: (
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <rect x="3" y="4" width="18" height="16" rx="2" />
        <circle cx="9" cy="10" r="2" />
        <path d="M6.5 16a3 3 0 0 1 5 0" />
        <line x1="14" y1="9" x2="18" y2="9" />
        <line x1="14" y1="13" x2="18" y2="13" />
      </svg>
    ),
  },
  {
    id: 'book-car',
    title: 'השכרת רכב',
    description: 'חיפוש רכבים זמינים, השוואת דגמים ובחירת תאריכי השכרה.',
    route: '/vehicle-search',
    status: 'active',
    icon: (
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M5 17h14v-5l-2-5H7L5 12v5z" />
        <circle cx="7.5" cy="17.5" r="1.5" />
        <circle cx="16.5" cy="17.5" r="1.5" />
      </svg>
    ),
  },
  {
    id: 'my-orders',
    title: 'ההזמנות שלי',
    description: 'מעקב אחר הזמנות פעילות, היסטוריית השכרות ופרטי איסוף והחזרה.',
    route: '/orders',
    status: 'coming_soon',
    icon: (
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2" />
        <rect x="9" y="3" width="6" height="4" rx="1" />
        <line x1="9" y1="12" x2="15" y2="12" />
        <line x1="9" y1="16" x2="13" y2="16" />
      </svg>
    ),
  },
  {
    id: 'customer-profile',
    title: 'פרופיל לקוח',
    description: 'ניהול פרטים אישיים, פרטי קשר ואימות רישיון נהיגה.',
    route: '/profile',
    status: 'coming_soon',
    icon: (
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
        <circle cx="12" cy="7" r="4" />
      </svg>
    ),
  },
];

function FeatureCard({ feature }) {
  const isActive = feature.status === 'active';

  const cardContent = (
    <>
      <div>
        <div className="hub-card__top">
          <span className="hub-card__icon" aria-hidden="true">
            {feature.icon}
          </span>
          <span className={`status-badge ${isActive ? 'status-badge--active' : 'status-badge--soon'}`}>
            {isActive ? 'פעיל' : 'בקרוב'}
          </span>
        </div>

        <h2 className="hub-card__title" style={{ marginTop: 16 }}>
          {feature.title}
        </h2>
        <p className="hub-card__desc">{feature.description}</p>
      </div>

      <div className="hub-card__footer">
        {isActive ? (
          <span className="hub-card__cta">
            כניסה למסך
            <span aria-hidden="true">←</span>
          </span>
        ) : (
          <span className="hub-card__locked">יהיה זמין בפיתוח עתידי</span>
        )}
      </div>
    </>
  );

  if (isActive) {
    return (
      <Link to={feature.route} className="hub-card hub-card--active">
        {cardContent}
      </Link>
    );
  }

  return (
    <div className="hub-card hub-card--disabled" aria-disabled="true">
      {cardContent}
    </div>
  );
}

/**
 * מרכז ניווט זמני לפיתוח ובדיקות עבור מערכת Car-HybRent.
 */
function DeveloperHub({ userEmail, authToken, onLogout }) {
  return (
    <div className="app-shell">
      <AppHeader userEmail={userEmail} onLogout={onLogout} />

      <main className="page-container">
        <div className="hub-hero-bar">
          <section className="page-hero" style={{ marginBottom: 0 }}>
            <span className="page-hero__eyebrow">מרכז ניווט זמני לפיתוח</span>
            <h1 className="page-hero__title">Car-HybRent</h1>
            <p className="page-hero__subtitle">מרכז השירות האישי</p>
          </section>

          <NotificationCenter authToken={authToken} onLogout={onLogout} />
        </div>

        <section className="hub-grid" aria-label="אפשרויות השירות במערכת">
          {HUB_FEATURES.map((feature) => (
            <FeatureCard key={feature.id} feature={feature} />
          ))}
        </section>
      </main>
    </div>
  );
}

export default DeveloperHub;
