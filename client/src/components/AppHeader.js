import React from 'react';
import { Link } from 'react-router-dom';

/**
 * סרגל ניווט עליון משותף למסכים המאומתים של Car-HybRent.
 */
function AppHeader({ userEmail, onLogout }) {
  return (
    <header className="app-header">
      <div className="app-header__inner">
        <Link to="/" className="app-brand">
          <span className="app-brand__logo" aria-hidden="true">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M5 17h14v-5l-2-5H7L5 12v5z" />
              <circle cx="7.5" cy="17.5" r="1.5" />
              <circle cx="16.5" cy="17.5" r="1.5" />
            </svg>
          </span>
          <div>
            <p className="app-brand__name">Car-HybRent</p>
            <p className="app-brand__tag">מערכת ניהול והשכרת רכבים</p>
          </div>
        </Link>

        <div className="app-header__user">
          {userEmail && <span className="user-pill">{userEmail}</span>}
          <button type="button" className="btn btn-secondary" onClick={onLogout}>
            התנתק
          </button>
        </div>
      </div>
    </header>
  );
}

export default AppHeader;
