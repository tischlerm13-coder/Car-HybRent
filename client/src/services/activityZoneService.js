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
 * שליפת רשימת אזורי הפעילות העירוניים הפעילים מהשרת.
 */
export async function getActiveActivityZones(authToken) {
  if (!authToken) {
    throw createApiError('נדרשת התחברות לצפייה באזורי הפעילות', 401);
  }

  const data = await requestJson(
    `${SERVER_URL}/api/activity-zones`,
    {
      method: 'GET',
      headers: {
        Authorization: `Bearer ${authToken}`,
      },
    },
    'לא ניתן לטעון את רשימת אזורי הפעילות'
  );

  return Array.isArray(data) ? data : [];
}
