const SERVER_URL = process.env.REACT_APP_SERVER_URL || 'http://localhost:8000';
const BASE_URL = `${SERVER_URL}/api/driver-license-uploads`;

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

function resolveErrorMessage(status, detail, fallbackMessage) {
  if (typeof detail === 'string' && detail.trim()) {
    return detail.trim();
  }

  switch (status) {
    case 401:
      return 'פג תוקף ההתחברות או שהטוקן אינו תקף. נא להתחבר מחדש.';
    case 404:
      return 'לא נמצא רישיון נהיגה שמור עבור החשבון.';
    case 413:
      return 'הקובץ גדול מדי. הגודל המרבי המותר הוא 5 MB.';
    case 400:
    case 415:
      return 'פורמט הקובץ אינו תקין. ניתן להעלות קבצי JPEG, PNG או PDF בלבד.';
    case 503:
      return 'שירות האחסון אינו זמין כרגע. נא לנסות שוב בעוד מספר רגעים.';
    default:
      return fallbackMessage;
  }
}

async function safeFetch(url, options) {
  try {
    return await fetch(url, options);
  } catch {
    throw createApiError('לא ניתן להתחבר לשרת. נא לוודא שהשרת פעיל ולנסות שוב.', 0);
  }
}

/**
 * שליפת מטא-דאטה וסטטוס של רישיון הנהיגה שהועלה עבור המשתמש המחובר.
 */
export async function getDriverLicenseUpload(authToken) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לצפייה ברישיון הנהיגה.', 401);
  }

  const response = await safeFetch(BASE_URL, {
    method: 'GET',
    headers: {
      Authorization: `Bearer ${authToken}`,
    },
  });
  const data = await parseJsonSafe(response);

  if (!response.ok) {
    throw createApiError(
      resolveErrorMessage(response.status, data.detail, 'אירעה שגיאה בטעינת פרטי רישיון הנהיגה.'),
      response.status
    );
  }

  return {
    has_upload: Boolean(data.has_upload),
    upload: data.upload || null,
  };
}

/**
 * העלאה או החלפה של קובץ רישיון נהיגה (multipart/form-data, שדה file).
 * אין להגדיר Content-Type ידנית כדי שהדפדפן יוסיף boundary אוטומטית.
 */
export async function uploadDriverLicense(authToken, file) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות להעלאת רישיון נהיגה.', 401);
  }

  const formData = new FormData();
  formData.append('file', file);

  const response = await safeFetch(BASE_URL, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${authToken}`,
    },
    body: formData,
  });
  const data = await parseJsonSafe(response);

  if (!response.ok) {
    throw createApiError(
      resolveErrorMessage(response.status, data.detail, 'העלאת רישיון הנהיגה נכשלה. נא לנסות שוב.'),
      response.status
    );
  }

  return {
    message: data.message || '',
    replaced: Boolean(data.replaced),
    upload: data.upload || null,
    extraction: data.extraction || null,
  };
}

/**
 * בקשת קישור צפייה זמני (Signed URL) עבור קובץ רישיון הנהיגה השמור ב-Bucket הפרטי.
 */
export async function getDriverLicenseSignedUrl(authToken) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לצפייה בקובץ רישיון הנהיגה.', 401);
  }

  const response = await safeFetch(`${BASE_URL}/signed-url`, {
    method: 'GET',
    headers: {
      Authorization: `Bearer ${authToken}`,
    },
  });
  const data = await parseJsonSafe(response);

  if (!response.ok) {
    throw createApiError(
      resolveErrorMessage(response.status, data.detail, 'לא ניתן היה ליצור קישור צפייה זמני לקובץ.'),
      response.status
    );
  }

  if (!data.signed_url) {
    throw createApiError('לא התקבל קישור צפייה תקין מהשרת.', 502);
  }

  return {
    signed_url: data.signed_url,
    expires_in: data.expires_in || 90,
    original_filename: data.original_filename || '',
    content_type: data.content_type || '',
    status: data.status || '',
  };
}
