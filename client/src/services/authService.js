const SERVER_URL = process.env.REACT_APP_SERVER_URL || 'http://localhost:8000';

const SERVER_FIELD_MAP = {
  identifier: 'identifier',
  username: 'username',
  email: 'email',
  password: 'password',
  confirm_password: 'confirmPassword',
};

async function parseJsonSafe(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

function mapServerFieldErrors(data) {
  const mapped = {};

  if (data && data.field_errors && typeof data.field_errors === 'object') {
    Object.entries(data.field_errors).forEach(([key, value]) => {
      const clientKey = SERVER_FIELD_MAP[key] || key;
      if (typeof value === 'string' && value.trim()) {
        mapped[clientKey] = value;
      }
    });
  } else if (data && Array.isArray(data.detail)) {
    data.detail.forEach((item) => {
      if (!item || !Array.isArray(item.loc)) return;
      const rawField = item.loc[item.loc.length - 1];
      const clientKey = SERVER_FIELD_MAP[rawField];
      if (clientKey && typeof item.msg === 'string') {
        mapped[clientKey] = item.msg.replace(/^Value error,\s*/i, '');
      }
    });
  }

  return mapped;
}

function createAuthError(message, status, fieldErrors = {}) {
  const error = new Error(message);
  error.status = status;
  error.fieldErrors = fieldErrors;
  return error;
}

/**
 * הרשמת משתמש חדש דרך שרת FastAPI.
 */
export async function registerUser({ username, email, password, confirmPassword }) {
  let response;
  try {
    response = await fetch(`${SERVER_URL}/api/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username: String(username || '').trim(),
        email: String(email || '').trim().toLowerCase(),
        password: String(password || ''),
        confirm_password: String(confirmPassword || ''),
      }),
    });
  } catch {
    throw createAuthError('לא ניתן להתחבר לשרת. ודא שהשרת פועל ונסה שוב.', 0);
  }

  const data = await parseJsonSafe(response);

  if (!response.ok) {
    const fieldErrors = mapServerFieldErrors(data);
    const detailMessage =
      typeof data.detail === 'string' && data.detail.trim()
        ? data.detail
        : Object.values(fieldErrors)[0] || 'אירעה שגיאה במהלך ההרשמה';
    throw createAuthError(detailMessage, response.status, fieldErrors);
  }

  return data;
}

/**
 * התחברות משתמש קיים באמצעות שם משתמש או כתובת מייל דרך שרת FastAPI.
 */
export async function loginUser({ identifier, email, password }) {
  const loginIdentifier = String(identifier ?? email ?? '').trim();

  let response;
  try {
    response = await fetch(`${SERVER_URL}/api/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        identifier: loginIdentifier,
        password: String(password || ''),
      }),
    });
  } catch {
    throw createAuthError('לא ניתן להתחבר לשרת. ודא שהשרת פועל ונסה שוב.', 0);
  }

  const data = await parseJsonSafe(response);

  if (!response.ok) {
    const fieldErrors = mapServerFieldErrors(data);
    const detailMessage =
      typeof data.detail === 'string' && data.detail.trim()
        ? data.detail
        : 'שם משתמש/אימייל או סיסמה שגויים';
    throw createAuthError(detailMessage, response.status, fieldErrors);
  }

  return data;
}
