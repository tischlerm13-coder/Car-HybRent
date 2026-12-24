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

function buildAuthHeaders(authToken) {
  return {
    Authorization: `Bearer ${authToken}`,
  };
}

/**
 * שליפת רשימת ההתראות ומספר ההתראות שלא נקראו של המשתמש המחובר.
 */
export async function getNotifications(authToken) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לצפייה בהתראות', 401);
  }

  const response = await fetch(`${SERVER_URL}/api/notifications`, {
    method: 'GET',
    headers: buildAuthHeaders(authToken),
  });
  const data = await parseJsonSafe(response);

  if (!response.ok) {
    throw createApiError(
      (data && data.detail) || 'אירעה שגיאה בטעינת ההתראות',
      response.status
    );
  }

  return {
    notifications: Array.isArray(data?.notifications) ? data.notifications : [],
    unread_count: typeof data?.unread_count === 'number' ? data.unread_count : 0,
  };
}

/**
 * סימון התראה כנקראה עבור המשתמש המחובר.
 */
export async function markNotificationAsRead(authToken, notificationId) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לעדכון התראה', 401);
  }

  const response = await fetch(
    `${SERVER_URL}/api/notifications/${encodeURIComponent(notificationId)}/read`,
    {
      method: 'PATCH',
      headers: buildAuthHeaders(authToken),
    }
  );
  const data = await parseJsonSafe(response);

  if (!response.ok) {
    throw createApiError(
      (data && data.detail) || 'אירעה שגיאה בעדכון סטטוס ההתראה',
      response.status
    );
  }

  return data;
}
