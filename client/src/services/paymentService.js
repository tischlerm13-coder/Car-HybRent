const SERVER_URL = 'http://localhost:8000';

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
 * שליפת אמצעי התשלום של המשתמש המחובר מתוך שרת FastAPI (Supabase).
 */
export async function getPaymentMethods(authToken) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לצפייה באמצעי התשלום', 401);
  }

  const response = await fetch(`${SERVER_URL}/api/payment-methods`, {
    method: 'GET',
    headers: buildAuthHeaders(authToken),
  });
  const data = await parseJsonSafe(response);

  if (!response.ok) {
    throw createApiError(data.detail || 'שגיאה בטעינת אמצעי התשלום', response.status);
  }

  return data.payment_methods || [];
}

/**
 * שמירת אמצעי תשלום חדש ב-Supabase דרך שרת FastAPI המאומת.
 * שולח פרטים לא רגישים בלבד (ללא מספר כרטיס מלא וללא CVV).
 */
export async function createPaymentMethod(authToken, payload) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות להוספת אמצעי תשלום', 401);
  }

  const safeBody = {
    card_brand: String(payload.card_brand || '').trim(),
    card_last_four: String(payload.card_last_four || '').trim(),
    expiry_month: Number(payload.expiry_month),
    expiry_year: Number(payload.expiry_year),
    is_default: Boolean(payload.is_default),
  };

  const response = await fetch(`${SERVER_URL}/api/payment-methods`, {
    method: 'POST',
    headers: buildAuthHeaders(authToken, true),
    body: JSON.stringify(safeBody),
  });
  const data = await parseJsonSafe(response);

  if (!response.ok) {
    throw createApiError(data.detail || 'שמירת אמצעי התשלום נכשלה', response.status);
  }

  return data;
}

/**
 * עדכון פרטים מותרים של אמצעי תשלום קיים.
 */
export async function updatePaymentMethod(authToken, paymentMethodId, payload) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לעדכון אמצעי תשלום', 401);
  }

  const safeBody = {};
  if (payload.card_brand !== undefined) safeBody.card_brand = String(payload.card_brand).trim();
  if (payload.card_last_four !== undefined) safeBody.card_last_four = String(payload.card_last_four).trim();
  if (payload.expiry_month !== undefined) safeBody.expiry_month = Number(payload.expiry_month);
  if (payload.expiry_year !== undefined) safeBody.expiry_year = Number(payload.expiry_year);
  if (payload.is_default !== undefined) safeBody.is_default = Boolean(payload.is_default);

  const response = await fetch(`${SERVER_URL}/api/payment-methods/${encodeURIComponent(paymentMethodId)}`, {
    method: 'PATCH',
    headers: buildAuthHeaders(authToken, true),
    body: JSON.stringify(safeBody),
  });
  const data = await parseJsonSafe(response);

  if (!response.ok) {
    throw createApiError(data.detail || 'עדכון אמצעי התשלום נכשל', response.status);
  }

  return data;
}

/**
 * מחיקת אמצעי תשלום של המשתמש המחובר.
 */
export async function deletePaymentMethod(authToken, paymentMethodId) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות למחיקת אמצעי תשלום', 401);
  }

  const response = await fetch(`${SERVER_URL}/api/payment-methods/${encodeURIComponent(paymentMethodId)}`, {
    method: 'DELETE',
    headers: buildAuthHeaders(authToken),
  });
  const data = await parseJsonSafe(response);

  if (!response.ok) {
    throw createApiError(data.detail || 'מחיקת אמצעי התשלום נכשלה', response.status);
  }

  return data;
}
