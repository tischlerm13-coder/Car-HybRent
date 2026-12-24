import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { getNotifications, markNotificationAsRead } from '../services/notificationService';

function formatNotificationDate(isoTimestamp) {
  if (!isoTimestamp) return '';
  const dateObj = new Date(isoTimestamp);
  if (Number.isNaN(dateObj.getTime())) return '';
  return dateObj.toLocaleString('he-IL', {
    dateStyle: 'short',
    timeStyle: 'short',
  });
}

/**
 * אזור התראות קומפקטי לדף הבית: כפתור פעמון עם תגית unread וחלונית נפתחת בלחיצה.
 * אינו מסמן התראות כנקראות אוטומטית בעת פתיחה.
 */
function NotificationCenter({ authToken, onLogout }) {
  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isOpen, setIsOpen] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [markingId, setMarkingId] = useState(null);
  const [errorMessage, setErrorMessage] = useState('');
  const wrapperRef = useRef(null);

  const fetchNotifications = useCallback(
    async ({ showLoading = false } = {}) => {
      if (!authToken) return;
      if (showLoading) {
        setIsLoading(true);
      }
      setErrorMessage('');

      try {
        const data = await getNotifications(authToken);
        setNotifications(data.notifications);
        setUnreadCount(data.unread_count);
      } catch (err) {
        if (err.status === 401) {
          onLogout();
          return;
        }
        setErrorMessage(err.message || 'לא ניתן לטעון התראות כעת');
      } finally {
        if (showLoading) {
          setIsLoading(false);
        }
      }
    },
    [authToken, onLogout]
  );

  // טעינה ראשונית של מונה ההתראות בעת כניסה לדף הבית
  useEffect(() => {
    fetchNotifications({ showLoading: false });
  }, [fetchNotifications]);

  // סגירת החלונית בלחיצה מחוץ לאזור או במקש Escape
  useEffect(() => {
    if (!isOpen) return undefined;

    const handleClickOutside = (event) => {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target)) {
        setIsOpen(false);
      }
    };
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setIsOpen(false);
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen]);

  const handleTogglePanel = () => {
    const nextOpen = !isOpen;
    setIsOpen(nextOpen);
    if (nextOpen) {
      fetchNotifications({ showLoading: true });
    }
  };

  const handleMarkAsRead = async (notificationId) => {
    if (markingId) return;
    setMarkingId(notificationId);
    setErrorMessage('');

    try {
      const data = await markNotificationAsRead(authToken, notificationId);
      const updatedItem = data?.notification;
      setNotifications((prev) =>
        prev.map((item) =>
          item.id === notificationId
            ? updatedItem || { ...item, is_read: true }
            : item
        )
      );
      if (typeof data?.unread_count === 'number') {
        setUnreadCount(data.unread_count);
      } else {
        setUnreadCount((prev) => Math.max(0, prev - 1));
      }
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setErrorMessage(err.message || 'לא ניתן לסמן את ההתראה כנקראה');
    } finally {
      setMarkingId(null);
    }
  };

  return (
    <div className="notification-wrapper" ref={wrapperRef}>
      <button
        type="button"
        className="btn btn-secondary notification-trigger"
        onClick={handleTogglePanel}
        aria-expanded={isOpen}
        aria-haspopup="true"
        aria-label={unreadCount > 0 ? `התראות (${unreadCount} שלא נקראו)` : 'התראות'}
      >
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
          <path d="M13.73 21a2 2 0 0 1-3.46 0" />
        </svg>
        <span>התראות</span>
        {unreadCount > 0 && (
          <span className="notification-badge" data-testid="unread-badge">
            {unreadCount}
          </span>
        )}
      </button>

      {isOpen && (
        <section className="notification-panel" aria-label="רשימת התראות">
          <div className="notification-panel__header">
            <h2 className="notification-panel__title">התראות</h2>
            <button
              type="button"
              className="btn btn-ghost notification-panel__close"
              onClick={() => setIsOpen(false)}
              aria-label="סגור חלונית התראות"
            >
              ✕
            </button>
          </div>

          {errorMessage && (
            <div className="alert alert--error" role="alert" style={{ marginBottom: 12 }}>
              <span>{errorMessage}</span>
            </div>
          )}

          {isLoading ? (
            <div className="notification-panel__loading" aria-live="polite">
              <span className="spinner" aria-hidden="true" />
              <span>טוען התראות...</span>
            </div>
          ) : notifications.length === 0 ? (
            <p className="notification-panel__empty">אין התראות חדשות</p>
          ) : (
            <ul className="notification-list">
              {notifications.map((notification) => {
                const isUnread = !notification.is_read;
                const formattedDate = formatNotificationDate(notification.created_at);
                const isMarkingThis = markingId === notification.id;

                return (
                  <li
                    key={notification.id}
                    className={`notification-item ${
                      isUnread ? 'notification-item--unread' : 'notification-item--read'
                    }`}
                  >
                    <div className="notification-item__top">
                      <strong className="notification-item__title">
                        {isUnread && <span className="notification-dot" aria-hidden="true" />}
                        {notification.title}
                      </strong>
                      {formattedDate && (
                        <time className="notification-item__date" dateTime={notification.created_at}>
                          {formattedDate}
                        </time>
                      )}
                    </div>

                    <p className="notification-item__message">{notification.message}</p>

                    <div className="notification-item__actions">
                      {notification.action_path && (
                        <Link
                          to={notification.action_path}
                          className="btn btn-primary notification-item__cta"
                        >
                          המשך להזמנת רכב
                        </Link>
                      )}

                      {isUnread && (
                        <button
                          type="button"
                          className="btn btn-secondary notification-item__mark-read"
                          onClick={() => handleMarkAsRead(notification.id)}
                          disabled={Boolean(markingId)}
                        >
                          {isMarkingThis ? 'מסמן...' : 'סמן כנקרא'}
                        </button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}

export default NotificationCenter;
