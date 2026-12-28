import React, { useState } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import Hello from './Hello';
import AuthPage from './components/AuthPage';
import DeveloperHub from './components/DeveloperHub';
import PaymentMethodPage from './components/PaymentMethodPage';
import VehicleCategoriesPage from './components/VehicleCategoriesPage';
import VehiclesPage from './components/VehiclesPage';
import VehicleSearchPage from './components/VehicleSearchPage';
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

  const [loggedInUser, setLoggedInUser] = useState(initialSession ? initialSession.email : null);
  const [authToken, setAuthToken] = useState(initialSession ? initialSession.token : null);

  const handleLoginSuccess = ({ email, token, username }) => {
    setLoggedInUser(email);
    setAuthToken(token || null);
    if (token) {
      sessionStorage.setItem(
        AUTH_STORAGE_KEY,
        JSON.stringify({ email, username: username || null, token })
      );
    }
  };

  const handleLogout = () => {
    sessionStorage.removeItem(AUTH_STORAGE_KEY);
    setLoggedInUser(null);
    setAuthToken(null);
  };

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
            <AuthPage onLoginSuccess={handleLoginSuccess} />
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
      {/* TODO: להגביל גישה למסך /vehicles לתפקיד מנהל (Admin) כשמערכת התפקידים/RBAC תמומש */}
      <Route
        path="/vehicles"
        element={
          loggedInUser && authToken ? (
            <VehiclesPage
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
        path="/vehicle-search"
        element={
          loggedInUser && authToken ? (
            <VehicleSearchPage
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
