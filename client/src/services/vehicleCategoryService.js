const SERVER_URL = process.env.REACT_APP_SERVER_URL || 'http://localhost:8000';
const BASE_PATH = '/api/vehicle-categories';

async function parseJsonSafe(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

function createApiError(message, status) {
  const error = new Error(message);
  error.status = status;
  return error;
}

function extractErrorMessage(data, fallbackMessage) {
  if (!data || typeof data !== 'object') {
    return fallbackMessage;
  }

  if (typeof data.detail === 'string' && data.detail.trim()) {
    return data.detail.trim();
  }

  // FastAPI מחזיר שגיאות 422 כמערך של אובייקטי ולידציה
  if (Array.isArray(data.detail) && data.detail.length > 0) {
    const messages = data.detail
      .map((item) => {
        if (typeof item === 'string') return item.trim();
        if (item && typeof item.msg === 'string') {
          return item.msg.replace(/^Value error,\s*/i, '').trim();
        }
        return null;
      })
      .filter(Boolean);

    if (messages.length > 0) {
      return messages.join(' | ');
    }
  }

  if (typeof data.message === 'string' && data.message.trim()) {
    return data.message.trim();
  }

  return fallbackMessage;
}

function buildAuthHeaders(authToken, includeJson = false) {
  const headers = {
    Authorization: `Bearer ${authToken}`,
  };
  if (includeJson) {
    headers['Content-Type'] = 'application/json';
  }
  return headers;
}

function normalizeCategoryName(rawName) {
  return String(rawName ?? '').trim().replace(/\s+/g, ' ');
}

/**
 * בונה את גוף הבקשה עם 5 השדות המותרים בלבד (ללא id, created_at או updated_at),
 * בהתאם ל-extra="forbid" בשרת.
 */
function buildCategoryPayload(payload) {
  return {
    name: normalizeCategoryName(payload.name),
    rate_per_minute: Number(payload.rate_per_minute),
    rate_per_hour: Number(payload.rate_per_hour),
    max_daily_rate: Number(payload.max_daily_rate),
    rate_per_km: Number(payload.rate_per_km),
  };
}

async function requestJson(url, options, fallbackErrorMessage) {
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw createApiError('לא ניתן להתחבר לשרת. נא לוודא שהשרת פעיל ולנסות שוב.', 0);
  }

  const data = await parseJsonSafe(response);

  if (!response.ok) {
    throw createApiError(extractErrorMessage(data, fallbackErrorMessage), response.status);
  }

  return data;
}

/**
 * שליפת כל קטגוריות הרכב ותעריפי הבסיס ממוינות לפי שם.
 */
export async function getVehicleCategories(authToken) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לצפייה בקטגוריות הרכב', 401);
  }

  const data = await requestJson(
    `${SERVER_URL}${BASE_PATH}`,
    {
      method: 'GET',
      headers: buildAuthHeaders(authToken),
    },
    'שגיאה בטעינת קטגוריות הרכב'
  );

  return Array.isArray(data) ? data : [];
}

/**
 * יצירת קטגוריית רכב חדשה.
 */
export async function createVehicleCategory(authToken, payload) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות להוספת קטגוריית רכב', 401);
  }

  return requestJson(
    `${SERVER_URL}${BASE_PATH}`,
    {
      method: 'POST',
      headers: buildAuthHeaders(authToken, true),
      body: JSON.stringify(buildCategoryPayload(payload)),
    },
    'שמירת קטגוריית הרכב נכשלה'
  );
}

/**
 * עדכון קטגוריית רכב קיימת לפי מזהה UUID.
 */
export async function updateVehicleCategory(authToken, categoryId, payload) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לעדכון קטגוריית רכב', 401);
  }

  return requestJson(
    `${SERVER_URL}${BASE_PATH}/${encodeURIComponent(categoryId)}`,
    {
      method: 'PUT',
      headers: buildAuthHeaders(authToken, true),
      body: JSON.stringify(buildCategoryPayload(payload)),
    },
    'עדכון קטגוריית הרכב נכשל'
  );
}

/**
 * מחיקת קטגוריית רכב לפי מזהה UUID.
 */
export async function deleteVehicleCategory(authToken, categoryId) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות למחיקת קטגוריית רכב', 401);
  }

  return requestJson(
    `${SERVER_URL}${BASE_PATH}/${encodeURIComponent(categoryId)}`,
    {
      method: 'DELETE',
      headers: buildAuthHeaders(authToken),
    },
    'מחיקת קטגוריית הרכב נכשלה'
  );
}
