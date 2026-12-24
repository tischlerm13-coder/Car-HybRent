import React, { useState } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import Hello from './Hello';
import DeveloperHub from './components/DeveloperHub';
import PaymentMethodPage from './components/PaymentMethodPage';
import VehicleCategoriesPage from './components/VehicleCategoriesPage';
import DriverLicensePage from './components/DriverLicensePage';
import DriverLicenseUploadPage from './components/DriverLicenseUploadPage';
import BookingPlaceholderPage from './components/BookingPlaceholderPage';
import './styles/app.css';

// כתובת השרת — React מדבר עם השרת דרך כתובת זו
const SERVER_URL = 'http://localhost:8000';
const AUTH_STORAGE_KEY = 'car_hybrent_session';

function readStoredSession() {
  try {
    const raw = sessionStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed && parsed.email && parsed.token) {
      return parsed;
    }
    return null;
  } catch {
    return null;
  }
}

function App() {
  const initialSession = readStoredSession();

  // משתני state — כמו משתנים גלובליים שגורמים לדף להתרענן כשמשתנים
  const [mode, setMode] = useState('login');      // 'login' או 'register'
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [message, setMessage] = useState('');
  const [isError, setIsError] = useState(false);
  const [loggedInUser, setLoggedInUser] = useState(initialSession ? initialSession.email : null);
  const [authToken, setAuthToken] = useState(initialSession ? initialSession.token : null);

  // פונקציה לשליחת בקשה לשרת
  const handleSubmit = async () => {
    if (!email || !password) {
      setMessage('נא למלא מייל וסיסמה');
      setIsError(true);
      return;
    }

    const endpoint = mode === 'login' ? '/api/login' : '/api/register';

    try {
      const response = await fetch(`${SERVER_URL}${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password })
      });

      const data = await response.json();

      if (response.ok) {
        setMessage(data.message);
        setIsError(false);
        if (mode === 'login') {
          setLoggedInUser(email);
          setAuthToken(data.access_token || null);
          if (data.access_token) {
            sessionStorage.setItem(
              AUTH_STORAGE_KEY,
              JSON.stringify({ email, token: data.access_token })
            );
          }
        }
      } else {
        setMessage(data.detail || 'אירעה שגיאה');
        setIsError(true);
      }
    } catch (err) {
      setMessage('לא ניתן להתחבר לשרת');
      setIsError(true);
    }
  };

  const handleLogout = () => {
    sessionStorage.removeItem(AUTH_STORAGE_KEY);
    setLoggedInUser(null);
    setAuthToken(null);
    setEmail('');
    setPassword('');
    setMessage('');
    setIsError(false);
  };

  // מסך כניסה / הרשמה
  const loginPage = (
    <div style={styles.container}>
      <div style={styles.card}>
        <p style={{ textAlign: 'center', margin: 0, color: '#0369a1', fontWeight: 700, fontSize: '0.95rem' }}>
          Car-HybRent
        </p>
        <h1 style={styles.title}>
          {mode === 'login' ? '🔐 כניסה' : '📝 הרשמה'}
        </h1>

        <input
          style={styles.input}
          type="email"
          placeholder="כתובת מייל"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />

        <input
          style={styles.input}
          type="password"
          placeholder="סיסמה"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />

        <button style={styles.button} onClick={handleSubmit}>
          {mode === 'login' ? 'כניסה' : 'הרשמה'}
        </button>

        {message && (
          <p style={{ color: isError ? 'red' : 'green', textAlign: 'center', marginTop: 12 }}>
            {message}
          </p>
        )}

        <p style={{ textAlign: 'center', marginTop: 16, color: '#666' }}>
          {mode === 'login' ? 'אין לך חשבון? ' : 'כבר רשום? '}
          <span
            style={{ color: '#4f46e5', cursor: 'pointer', textDecoration: 'underline' }}
            onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setMessage(''); }}
          >
            {mode === 'login' ? 'הירשם כאן' : 'כנס כאן'}
          </span>
        </p>
      </div>
    </div>
  );

  // הדפים של האפליקציה — כל כתובת מציגה רכיב אחר, ומסכים מאומתים מוגנים בהתחברות
  return (
    <Routes>
      <Route
        path="/"
        element={
          loggedInUser && authToken ? (
            <DeveloperHub
              userEmail={loggedInUser}
              authToken={authToken}
              onLogout={handleLogout}
            />
          ) : (
            loginPage
          )
        }
      />
      <Route
        path="/payment-methods"
        element={
          loggedInUser && authToken ? (
            <PaymentMethodPage
              userEmail={loggedInUser}
              authToken={authToken}
              onLogout={handleLogout}
            />
          ) : (
            <Navigate to="/" replace />
          )
        }
      />
      {/* TODO: להגביל גישה למסך /vehicle-categories לתפקיד מנהל (Admin) כשמערכת התפקידים/RBAC תמומש */}
      <Route
        path="/vehicle-categories"
        element={
          loggedInUser && authToken ? (
            <VehicleCategoriesPage
              userEmail={loggedInUser}
              authToken={authToken}
              onLogout={handleLogout}
            />
          ) : (
            <Navigate to="/" replace />
          )
        }
      />
      <Route
        path="/driver-license"
        element={
          loggedInUser && authToken ? (
            <DriverLicensePage
              userEmail={loggedInUser}
              authToken={authToken}
              onLogout={handleLogout}
            />
          ) : (
            <Navigate to="/" replace />
          )
        }
      />
      <Route
        path="/driver-license-upload"
        element={
          loggedInUser && authToken ? (
            <DriverLicenseUploadPage
              userEmail={loggedInUser}
              authToken={authToken}
              onLogout={handleLogout}
            />
          ) : (
            <Navigate to="/" replace />
          )
        }
      />
      <Route
        path="/book-car"
        element={
          loggedInUser && authToken ? (
            <BookingPlaceholderPage
              userEmail={loggedInUser}
              onLogout={handleLogout}
            />
          ) : (
            <Navigate to="/" replace />
          )
        }
      />
      <Route
        path="/hello"
        element={<Hello user={loggedInUser} serverUrl={SERVER_URL} styles={styles} />}
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

const styles = {
  container: {
    minHeight: '100vh',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    background: '#f0f2f5',
    fontFamily: 'Arial, sans-serif',
    direction: 'rtl'
  },
  card: {
    background: 'white',
    padding: '40px',
    borderRadius: '12px',
    boxShadow: '0 4px 20px rgba(0,0,0,0.1)',
    width: '360px',
    display: 'flex',
    flexDirection: 'column',
    gap: '12px'
  },
  title: {
    textAlign: 'center',
    color: '#1a1a2e',
    marginBottom: '8px'
  },
  input: {
    padding: '12px',
    borderRadius: '8px',
    border: '1px solid #ddd',
    fontSize: '16px',
    outline: 'none',
    textAlign: 'right'
  },
  button: {
    padding: '12px',
    background: '#4f46e5',
    color: 'white',
    border: 'none',
    borderRadius: '8px',
    fontSize: '16px',
    cursor: 'pointer',
    marginTop: '4px'
  }
};

export default App;
