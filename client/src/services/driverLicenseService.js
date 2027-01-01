const SERVER_URL = 'http://localhost:8000';

async function parseJsonSafe(response) {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

function createApiError(message, status) {
  const error = new Error(message);
  error.status = status;
  return error;
}

/**
 * שליחת בקשת בדיקת תוקף רישיון נהיגה לשרת FastAPI באמצעות Bearer Token.
 * בתרחישי הדגמה (`VALID_SAMPLE` / `EXPIRED_SAMPLE`) נשלח מזהה התרחיש בלבד.
 * בתרחישי רישיון שהועלה (`UPLOADED_CONFIRMED` / `MANUAL_CONFIRMED`) נשלח גם `expiry_date`.
 */
export async function verifyDriverLicense(authToken, scenario, expiryDate = null) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לצורך בדיקת רישיון נהיגה', 401);
  }

  const payload = { scenario };
  if (expiryDate !== null && expiryDate !== undefined) {
    payload.expiry_date = expiryDate;
  }

  const response = await fetch(`${SERVER_URL}/api/driver-licenses/verify`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${authToken}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });

  const data = await parseJsonSafe(response);

  if (!response.ok) {
    throw createApiError(
      (data && data.detail) || 'אירעה שגיאה בעת בדיקת רישיון הנהיגה',
      response.status
    );
  }

  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    throw createApiError('התקבלה תשובה לא תקינה מהשרת', 502);
  }

  return data;
}
