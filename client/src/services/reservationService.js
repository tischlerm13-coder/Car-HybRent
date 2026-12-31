const SERVER_URL = process.env.REACT_APP_SERVER_URL || 'http://localhost:8000';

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
 * בונה מחרוזת ISO ללא היסט אזור זמן כך שהשרת ינרמל אותה ישירות ל-Asia/Jerusalem
 * בהתאם לשעון קיץ/חורף בתאריך הנבחר.
 */
export function buildIsraelDateTimeString(dateStr, timeStr) {
  return `${String(dateStr || '').trim()}T${String(timeStr || '').trim()}:00`;
}

function buildReservationPayload(payload) {
  return {
    vehicle_id: String(payload.vehicle_id || '').trim(),
    pickup_branch_id: String(payload.pickup_branch_id || '').trim(),
    return_branch_id: String(payload.return_branch_id || '').trim(),
    start_datetime: String(payload.start_datetime || '').trim(),
    end_datetime: String(payload.end_datetime || '').trim(),
  };
}

/**
 * שליפת רשימת הסניפים הפעילים מהשרת.
 */
export async function getActiveBranches(authToken) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לצפייה ברשימת הסניפים', 401);
  }

  const data = await requestJson(
    `${SERVER_URL}/api/branches`,
    {
      method: 'GET',
      headers: buildAuthHeaders(authToken),
    },
    'לא ניתן לטעון את רשימת הסניפים'
  );

  return Array.isArray(data) ? data : [];
}

/**
 * בדיקת התאמת וזמינות רכב בטווח תאריכים ושעות מול השרת (ללא יצירת שריון).
 */
export async function checkVehicleAvailability(authToken, payload) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לבדיקת זמינות רכב', 401);
  }

  return requestJson(
    `${SERVER_URL}/api/reservations/check-availability`,
    {
      method: 'POST',
      headers: buildAuthHeaders(authToken, true),
      body: JSON.stringify(buildReservationPayload(payload)),
    },
    'אירעה שגיאה בבדיקת זמינות הרכב'
  );
}

/**
 * יצירת בקשת שריון רכב חדשה בסטטוס PENDING_COMPLETION.
 */
export async function createReservationRequest(authToken, payload) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לשליחת בקשת שריון', 401);
  }

  return requestJson(
    `${SERVER_URL}/api/reservations`,
    {
      method: 'POST',
      headers: buildAuthHeaders(authToken, true),
      body: JSON.stringify(buildReservationPayload(payload)),
    },
    'שמירת בקשת השריון נכשלה'
  );
}

/**
 * שליפת פירוט מחיר מלא מהשרת עבור רכב וטווח תאריכים/שעות.
 */
export async function fetchPriceBreakdown(
  authToken,
  { vehicleId, startDatetime, endDatetime }
) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לחישוב פירוט המחיר', 401);
  }

  return requestJson(
    `${SERVER_URL}/api/reservations/price-breakdown`,
    {
      method: 'POST',
      headers: buildAuthHeaders(authToken, true),
      body: JSON.stringify({
        vehicle_id: String(vehicleId || '').trim(),
        start_datetime: String(startDatetime || '').trim(),
        end_datetime: String(endDatetime || '').trim(),
      }),
    },
    'לא ניתן לחשב את פירוט המחיר כעת'
  );
}

/**
 * אישור תנאי התמחור עבור בקשת שריון קיימת בצד השרת.
 */
export async function confirmReservationTerms(authToken, reservationId, termsAccepted) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לאישור תנאי התמחור', 401);
  }

  return requestJson(
    `${SERVER_URL}/api/reservations/${encodeURIComponent(String(reservationId || '').trim())}/confirm-terms`,
    {
      method: 'POST',
      headers: buildAuthHeaders(authToken, true),
      body: JSON.stringify({
        terms_accepted: Boolean(termsAccepted),
      }),
    },
    'אישור תנאי התמחור נכשל'
  );
}
