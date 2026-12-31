const SERVER_URL = process.env.REACT_APP_SERVER_URL || 'http://localhost:8000';
const BASE_PATH = '/api/vehicles';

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

/**
 * מסיר רווחים (' ') ומקפים ('-') בלבד כדי להתאים במדויק ללוגיקת הנרמול בשרת.
 */
export function normalizeLicensePlate(rawPlate) {
  return String(rawPlate ?? '').replace(/ /g, '').replace(/-/g, '');
}

/**
 * בונה את גוף הבקשה עם 7 השדות המותרים (ללא id, status, created_at או updated_at),
 * ותומך אופציונלית ב-home_branch_id ו-activity_zone_id אם נבחרו.
 */
function buildVehiclePayload(payload) {
  const body = {
    license_plate: normalizeLicensePlate(payload.license_plate),
    make: String(payload.make ?? '').trim(),
    model: String(payload.model ?? '').trim(),
    year: Number(payload.year),
    category_id: String(payload.category_id ?? '').trim(),
    propulsion_type: String(payload.propulsion_type ?? '').trim(),
    rental_model: String(payload.rental_model ?? '').trim(),
  };

  const homeBranchId = String(payload.home_branch_id ?? '').trim();
  const activityZoneId = String(payload.activity_zone_id ?? '').trim();

  if (homeBranchId) {
    body.home_branch_id = homeBranchId;
  }
  if (activityZoneId) {
    body.activity_zone_id = activityZoneId;
  }

  return body;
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
 * שליפת רשימת הרכבים בצי ממוינת לפי created_at יורד.
 */
export async function getVehicles(authToken) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לצפייה ברכבי הצי', 401);
  }

  const data = await requestJson(
    `${SERVER_URL}${BASE_PATH}`,
    {
      method: 'GET',
      headers: buildAuthHeaders(authToken),
    },
    'שגיאה בטעינת רשימת הרכבים'
  );

  return Array.isArray(data) ? data : [];
}

/**
 * קליטת רכב חדש למערכת (השרת קובע אוטומטית status = "preparing").
 */
export async function createVehicle(authToken, payload) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לקליטת רכב חדש', 401);
  }

  return requestJson(
    `${SERVER_URL}${BASE_PATH}`,
    {
      method: 'POST',
      headers: buildAuthHeaders(authToken, true),
      body: JSON.stringify(buildVehiclePayload(payload)),
    },
    'קליטת הרכב נכשלה'
  );
}

/**
 * עדכון שיוך תחנת אם / אזור פעילות עירוני עבור רכב קיים.
 */
export async function updateVehicleAssignment(authToken, vehicleId, { home_branch_id, activity_zone_id }) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לעדכון שיוך הרכב', 401);
  }

  const body = {
    home_branch_id: home_branch_id ? String(home_branch_id).trim() : null,
    activity_zone_id: activity_zone_id ? String(activity_zone_id).trim() : null,
  };

  return requestJson(
    `${SERVER_URL}${BASE_PATH}/${encodeURIComponent(vehicleId)}/assignment`,
    {
      method: 'PATCH',
      headers: buildAuthHeaders(authToken, true),
      body: JSON.stringify(body),
    },
    'עדכון שיוך הרכב נכשל'
  );
}

/**
 * שליפת רשימת היצרנים הייחודית עם מספר הרכבים לכל יצרן.
 */
export async function getVehicleManufacturers(authToken) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לצפייה ברשימת היצרנים', 401);
  }

  const data = await requestJson(
    `${SERVER_URL}${BASE_PATH}/manufacturers`,
    {
      method: 'GET',
      headers: buildAuthHeaders(authToken),
    },
    'שגיאה בטעינת רשימת היצרנים'
  );

  return Array.isArray(data) ? data : [];
}

/**
 * חיפוש רכבים לפי יצרן (תומך בהתאמה חלקית ולא רגישה לאותיות גדולות/קטנות).
 */
export async function searchVehiclesByManufacturer(authToken, manufacturer) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לחיפוש רכבים', 401);
  }

  const trimmed = String(manufacturer ?? '').trim();
  const query = new URLSearchParams({ manufacturer: trimmed }).toString();

  const data = await requestJson(
    `${SERVER_URL}${BASE_PATH}/search?${query}`,
    {
      method: 'GET',
      headers: buildAuthHeaders(authToken),
    },
    'אירעה שגיאה בחיפוש הרכבים'
  );

  return Array.isArray(data) ? data : [];
}

/**
 * חיפוש רכבים זמינים לפי תאריך ושעת התחלה וסיום של השכירות.
 */
export async function searchVehiclesByDateTime(authToken, startDateTime, endDateTime) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לחיפוש רכבים זמינים', 401);
  }

  const query = new URLSearchParams({
    start_datetime: String(startDateTime ?? '').trim(),
    end_datetime: String(endDateTime ?? '').trim(),
  }).toString();

  const data = await requestJson(
    `${SERVER_URL}${BASE_PATH}/search-by-datetime?${query}`,
    {
      method: 'GET',
      headers: buildAuthHeaders(authToken),
    },
    'אירעה שגיאה בחיפוש רכבים לפי זמן שכירות'
  );

  return Array.isArray(data) ? data : [];
}
