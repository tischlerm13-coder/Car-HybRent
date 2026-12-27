import React, { useRef, useState } from 'react';
import { loginUser, registerUser } from '../services/authService';

const MIN_USERNAME_LENGTH = 3;
const MAX_USERNAME_LENGTH = 30;
const MIN_PASSWORD_LENGTH = 8;
const MAX_PASSWORD_BYTES = 72;
const MAX_EMAIL_LENGTH = 255;

const USERNAME_REGEX = /^[\u05D0-\u05EAa-zA-Z0-9_-]+$/;
const EMAIL_REGEX = /^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

function getUtf8ByteLength(value) {
  if (typeof TextEncoder !== 'undefined') {
    return new TextEncoder().encode(value).length;
  }
  return value.length;
}

export function isValidEmail(rawEmail) {
  const email = String(rawEmail || '').trim().toLowerCase();
  if (!email || email.length > MAX_EMAIL_LENGTH || !EMAIL_REGEX.test(email)) {
    return false;
  }
  const [localPart, domain] = email.split('@');
  if (
    !localPart ||
    !domain ||
    localPart.startsWith('.') ||
    localPart.endsWith('.') ||
    localPart.includes('..') ||
    domain.startsWith('.') ||
    domain.endsWith('.') ||
    domain.includes('..')
  ) {
    return false;
  }
  if (domain.split('.').some((label) => label.startsWith('-') || label.endsWith('-'))) {
    return false;
  }
  return true;
}

export function validateRegisterForm({ username, email, password, confirmPassword }) {
  const errors = {};
  const trimmedUsername = String(username || '').trim();
  const trimmedEmail = String(email || '').trim().toLowerCase();
  const rawPassword = String(password || '');
  const rawConfirm = String(confirmPassword || '');

  if (!trimmedUsername) {
    errors.username = 'נא להזין שם משתמש';
  } else if (trimmedUsername.length < MIN_USERNAME_LENGTH) {
    errors.username = `שם המשתמש חייב להכיל לפחות ${MIN_USERNAME_LENGTH} תווים`;
  } else if (trimmedUsername.length > MAX_USERNAME_LENGTH) {
    errors.username = `שם המשתמש יכול להכיל עד ${MAX_USERNAME_LENGTH} תווים`;
  } else if (!USERNAME_REGEX.test(trimmedUsername)) {
    errors.username =
      'שם המשתמש יכול להכיל אותיות בעברית או באנגלית, ספרות, קו תחתון (_) או מקף (-) בלבד';
  }

  if (!trimmedEmail) {
    errors.email = 'נא להזין כתובת מייל';
  } else if (!isValidEmail(trimmedEmail)) {
    errors.email = 'פורמט כתובת המייל אינו תקין';
  }

  if (!rawPassword || !rawPassword.trim()) {
    errors.password = 'נא להזין סיסמה';
  } else if (rawPassword.length < MIN_PASSWORD_LENGTH) {
    errors.password = `הסיסמה חייבת להכיל לפחות ${MIN_PASSWORD_LENGTH} תווים`;
  } else if (getUtf8ByteLength(rawPassword) > MAX_PASSWORD_BYTES) {
    errors.password = 'הסיסמה ארוכה מדי (עד 72 תווים)';
  }

  if (!rawConfirm) {
    errors.confirmPassword = 'נא לאמת את הסיסמה';
  } else if (rawConfirm !== rawPassword) {
    errors.confirmPassword = 'הסיסמאות אינן תואמות';
  }

  return errors;
}

export function validateLoginForm({ identifier, password }) {
  const errors = {};
  const trimmedIdentifier = String(identifier || '').trim();
  const rawPassword = String(password || '');

  if (!trimmedIdentifier) {
    errors.identifier = 'נא להזין שם משתמש או אימייל';
  } else if (trimmedIdentifier.includes('@')) {
    if (!isValidEmail(trimmedIdentifier)) {
      errors.identifier = 'פורמט כתובת המייל אינו תקין';
    }
  } else if (
    trimmedIdentifier.length < MIN_USERNAME_LENGTH ||
    trimmedIdentifier.length > MAX_USERNAME_LENGTH ||
    !USERNAME_REGEX.test(trimmedIdentifier)
  ) {
    errors.identifier = 'שם המשתמש אינו תקין (3–30 תווים, ללא רווחים)';
  }

  if (!rawPassword) {
    errors.password = 'נא להזין סיסמה';
  }

  return errors;
}

/**
 * מסך הכניסה וההרשמה של מערכת Car-HybRent.
 */
function AuthPage({ onLoginSuccess }) {
  const [mode, setMode] = useState('login'); // 'login' | 'register'
  const [identifier, setIdentifier] = useState('');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [fieldErrors, setFieldErrors] = useState({});
  const [banner, setBanner] = useState(null); // { type: 'success' | 'error', text: string }
  const [isSubmitting, setIsSubmitting] = useState(false);

  const identifierRef = useRef(null);
  const usernameRef = useRef(null);
  const emailRef = useRef(null);
  const passwordRef = useRef(null);
  const confirmPasswordRef = useRef(null);

  const isRegister = mode === 'register';

  const focusFirstInvalidField = (errors) => {
    const fieldOrder = isRegister
      ? ['username', 'email', 'password', 'confirmPassword']
      : ['identifier', 'password'];
    const refs = {
      identifier: identifierRef,
      username: usernameRef,
      email: emailRef,
      password: passwordRef,
      confirmPassword: confirmPasswordRef,
    };
    const firstKey = fieldOrder.find((key) => errors[key]);
    if (firstKey && refs[firstKey]?.current) {
      refs[firstKey].current.focus();
    }
  };

  const handleModeSwitch = (nextMode) => {
    if (nextMode === mode || isSubmitting) return;
    setMode(nextMode);
    setFieldErrors({});
    setBanner(null);
    setPassword('');
    setConfirmPassword('');
  };

  const revalidateFieldIfErrored = (fieldName, nextValues) => {
    setFieldErrors((prev) => {
      const shouldCheckField = Boolean(prev[fieldName]);
      const shouldCheckConfirm =
        isRegister && fieldName === 'password' && Boolean(prev.confirmPassword);

      if (!shouldCheckField && !shouldCheckConfirm) {
        return prev;
      }

      const fullErrors = isRegister
        ? validateRegisterForm(nextValues)
        : validateLoginForm(nextValues);

      const updated = { ...prev };
      if (shouldCheckField) {
        if (fullErrors[fieldName]) {
          updated[fieldName] = fullErrors[fieldName];
        } else {
          delete updated[fieldName];
        }
      }
      if (shouldCheckConfirm) {
        if (fullErrors.confirmPassword) {
          updated.confirmPassword = fullErrors.confirmPassword;
        } else {
          delete updated.confirmPassword;
        }
      }
      return updated;
    });
  };

  const handleFieldBlur = (fieldName) => {
    const values = { identifier, username, email, password, confirmPassword };
    const value = values[fieldName];
    if (!value && !fieldErrors[fieldName]) {
      return;
    }

    const fullErrors = isRegister ? validateRegisterForm(values) : validateLoginForm(values);
    setFieldErrors((prev) => {
      const updated = { ...prev };
      if (fullErrors[fieldName]) {
        updated[fieldName] = fullErrors[fieldName];
      } else {
        delete updated[fieldName];
      }
      return updated;
    });
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (isSubmitting) return;

    const values = { identifier, username, email, password, confirmPassword };
    const validationErrors = isRegister
      ? validateRegisterForm(values)
      : validateLoginForm(values);

    if (Object.keys(validationErrors).length > 0) {
      setFieldErrors(validationErrors);
      setBanner(null);
      focusFirstInvalidField(validationErrors);
      return;
    }

    setFieldErrors({});
    setBanner(null);
    setIsSubmitting(true);

    try {
      if (isRegister) {
        const data = await registerUser(values);
        const registeredEmail = data?.user?.email || email.trim().toLowerCase();
        setUsername('');
        setEmail('');
        setPassword('');
        setConfirmPassword('');
        setIdentifier(registeredEmail);
        setFieldErrors({});
        setMode('login');
        setBanner({
          type: 'success',
          text: data.message || 'ההרשמה הושלמה בהצלחה! כעת ניתן להתחבר.',
        });
      } else {
        const data = await loginUser({ identifier, password });
        onLoginSuccess({
          email:
            data.email ||
            (identifier.includes('@') ? identifier.trim().toLowerCase() : ''),
          username: data.username || null,
          token: data.access_token || null,
        });
      }
    } catch (error) {
      const serverFieldErrors = error.fieldErrors || {};
      if (Object.keys(serverFieldErrors).length > 0) {
        setFieldErrors(serverFieldErrors);
        setBanner(null);
        focusFirstInvalidField(serverFieldErrors);
      } else {
        setBanner({
          type: 'error',
          text: error.message || 'אירעה שגיאה, נא לנסות שוב',
        });
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="auth-page">
      <main className="auth-card surface-card" aria-label={isRegister ? 'טופס הרשמה' : 'טופס כניסה'}>
        <div className="auth-brand">
          <span className="app-brand__logo" aria-hidden="true">
            <svg
              width="22"
              height="22"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M5 17h14v-5l-2-5H7L5 12v5z" />
              <circle cx="7.5" cy="17.5" r="1.5" />
              <circle cx="16.5" cy="17.5" r="1.5" />
            </svg>
          </span>
          <div>
            <p className="app-brand__name">Car-HybRent</p>
            <p className="app-brand__tag">מערכת ניהול והשכרת רכבים</p>
          </div>
        </div>

        <div className="auth-tabs" role="tablist" aria-label="בחירת מצב כניסה או הרשמה">
          <button
            type="button"
            role="tab"
            aria-selected={!isRegister}
            className={`auth-tab ${!isRegister ? 'auth-tab--active' : ''}`}
            onClick={() => handleModeSwitch('login')}
            disabled={isSubmitting}
          >
            כניסה
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={isRegister}
            className={`auth-tab ${isRegister ? 'auth-tab--active' : ''}`}
            onClick={() => handleModeSwitch('register')}
            disabled={isSubmitting}
          >
            הרשמה
          </button>
        </div>

        <header className="auth-header">
          <h1 className="auth-header__title">
            {isRegister ? 'יצירת חשבון חדש' : 'כניסה לחשבון'}
          </h1>
          <p className="auth-header__subtitle">
            {isRegister
              ? 'הירשמו באמצעות שם משתמש, כתובת מייל וסיסמה כדי להתחיל'
              : 'הזינו שם משתמש או כתובת מייל וסיסמה כדי להמשיך'}
          </p>
        </header>

        {banner && (
          <div
            className={`alert ${banner.type === 'success' ? 'alert--success' : 'alert--error'}`}
            role="alert"
          >
            <span>{banner.text}</span>
          </div>
        )}

        <form className="auth-form" onSubmit={handleSubmit} noValidate>
          {isRegister ? (
            <>
              <div className="form-field">
                <label className="form-field__label" htmlFor="auth-username">
                  שם משתמש
                </label>
                <input
                  ref={usernameRef}
                  id="auth-username"
                  name="username"
                  type="text"
                  autoComplete="username"
                  maxLength={MAX_USERNAME_LENGTH}
                  className={`form-field__input ${
                    fieldErrors.username ? 'form-field__input--error' : ''
                  }`}
                  placeholder="לדוגמה: yossi_cohen"
                  value={username}
                  onChange={(e) => {
                    const nextUsername = e.target.value;
                    setUsername(nextUsername);
                    revalidateFieldIfErrored('username', {
                      identifier,
                      username: nextUsername,
                      email,
                      password,
                      confirmPassword,
                    });
                  }}
                  onBlur={() => handleFieldBlur('username')}
                  disabled={isSubmitting}
                  aria-invalid={Boolean(fieldErrors.username)}
                  aria-describedby={
                    fieldErrors.username ? 'auth-username-error' : 'auth-username-hint'
                  }
                />
                {fieldErrors.username ? (
                  <span id="auth-username-error" className="form-field__error" role="alert">
                    {fieldErrors.username}
                  </span>
                ) : (
                  <span id="auth-username-hint" className="form-field__hint">
                    3–30 תווים: אותיות בעברית או באנגלית, ספרות, _ או -
                  </span>
                )}
              </div>

              <div className="form-field">
                <label className="form-field__label" htmlFor="auth-email">
                  כתובת מייל
                </label>
                <input
                  ref={emailRef}
                  id="auth-email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  className={`form-field__input form-field__input--ltr ${
                    fieldErrors.email ? 'form-field__input--error' : ''
                  }`}
                  placeholder="name@example.com"
                  value={email}
                  onChange={(e) => {
                    const nextEmail = e.target.value;
                    setEmail(nextEmail);
                    revalidateFieldIfErrored('email', {
                      identifier,
                      username,
                      email: nextEmail,
                      password,
                      confirmPassword,
                    });
                  }}
                  onBlur={() => handleFieldBlur('email')}
                  disabled={isSubmitting}
                  aria-invalid={Boolean(fieldErrors.email)}
                  aria-describedby={fieldErrors.email ? 'auth-email-error' : undefined}
                />
                {fieldErrors.email && (
                  <span id="auth-email-error" className="form-field__error" role="alert">
                    {fieldErrors.email}
                  </span>
                )}
              </div>
            </>
          ) : (
            <div className="form-field">
              <label className="form-field__label" htmlFor="auth-identifier">
                שם משתמש או אימייל
              </label>
              <input
                ref={identifierRef}
                id="auth-identifier"
                name="identifier"
                type="text"
                autoComplete="username"
                className={`form-field__input ${
                  fieldErrors.identifier ? 'form-field__input--error' : ''
                }`}
                placeholder="שם משתמש או name@example.com"
                value={identifier}
                onChange={(e) => {
                  const nextIdentifier = e.target.value;
                  setIdentifier(nextIdentifier);
                  revalidateFieldIfErrored('identifier', {
                    identifier: nextIdentifier,
                    username,
                    email,
                    password,
                    confirmPassword,
                  });
                }}
                onBlur={() => handleFieldBlur('identifier')}
                disabled={isSubmitting}
                aria-invalid={Boolean(fieldErrors.identifier)}
                aria-describedby={fieldErrors.identifier ? 'auth-identifier-error' : undefined}
              />
              {fieldErrors.identifier && (
                <span id="auth-identifier-error" className="form-field__error" role="alert">
                  {fieldErrors.identifier}
                </span>
              )}
            </div>
          )}

          <div className="form-field">
            <label className="form-field__label" htmlFor="auth-password">
              סיסמה
            </label>
            <input
              ref={passwordRef}
              id="auth-password"
              name="password"
              type="password"
              autoComplete={isRegister ? 'new-password' : 'current-password'}
              className={`form-field__input form-field__input--ltr ${
                fieldErrors.password ? 'form-field__input--error' : ''
              }`}
              placeholder={isRegister ? 'לפחות 8 תווים' : 'הזינו סיסמה'}
              value={password}
              onChange={(e) => {
                const nextPassword = e.target.value;
                setPassword(nextPassword);
                revalidateFieldIfErrored('password', {
                  identifier,
                  username,
                  email,
                  password: nextPassword,
                  confirmPassword,
                });
              }}
              onBlur={() => handleFieldBlur('password')}
              disabled={isSubmitting}
              aria-invalid={Boolean(fieldErrors.password)}
              aria-describedby={
                fieldErrors.password
                  ? 'auth-password-error'
                  : isRegister
                  ? 'auth-password-hint'
                  : undefined
              }
            />
            {fieldErrors.password ? (
              <span id="auth-password-error" className="form-field__error" role="alert">
                {fieldErrors.password}
              </span>
            ) : isRegister ? (
              <span id="auth-password-hint" className="form-field__hint">
                לפחות 8 תווים
              </span>
            ) : null}
          </div>

          {isRegister && (
            <div className="form-field">
              <label className="form-field__label" htmlFor="auth-confirm-password">
                אימות סיסמה
              </label>
              <input
                ref={confirmPasswordRef}
                id="auth-confirm-password"
                name="confirmPassword"
                type="password"
                autoComplete="new-password"
                className={`form-field__input form-field__input--ltr ${
                  fieldErrors.confirmPassword ? 'form-field__input--error' : ''
                }`}
                placeholder="הזינו שוב את הסיסמה"
                value={confirmPassword}
                onChange={(e) => {
                  const nextConfirm = e.target.value;
                  setConfirmPassword(nextConfirm);
                  revalidateFieldIfErrored('confirmPassword', {
                    identifier,
                    username,
                    email,
                    password,
                    confirmPassword: nextConfirm,
                  });
                }}
                onBlur={() => handleFieldBlur('confirmPassword')}
                disabled={isSubmitting}
                aria-invalid={Boolean(fieldErrors.confirmPassword)}
                aria-describedby={
                  fieldErrors.confirmPassword ? 'auth-confirm-password-error' : undefined
                }
              />
              {fieldErrors.confirmPassword && (
                <span id="auth-confirm-password-error" className="form-field__error" role="alert">
                  {fieldErrors.confirmPassword}
                </span>
              )}
            </div>
          )}

          <button type="submit" className="btn btn-primary auth-submit" disabled={isSubmitting}>
            {isSubmitting ? (
              <>
                <span className="spinner" aria-hidden="true" />
                {isRegister ? 'יוצר חשבון...' : 'מתחבר...'}
              </>
            ) : isRegister ? (
              'יצירת חשבון'
            ) : (
              'כניסה'
            )}
          </button>
        </form>

        <p className="auth-footer">
          {isRegister ? 'כבר יש לך חשבון? ' : 'אין לך עדיין חשבון? '}
          <button
            type="button"
            className="auth-link-btn"
            onClick={() => handleModeSwitch(isRegister ? 'login' : 'register')}
            disabled={isSubmitting}
          >
            {isRegister ? 'התחבר כאן' : 'הירשם כאן'}
          </button>
        </p>
      </main>
    </div>
  );
}

export default AuthPage;
