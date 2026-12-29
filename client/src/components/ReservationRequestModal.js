import React, { useEffect, useState } from 'react';

/**
 * נתוני הדגמה זמניים עבור סניפים (ללא מזהי UUID אמיתיים).
 * ב-Task 3 הרשימה תוחלף בנתונים המגיעים מהשרת דרך GET /api/branches.
 */
export const DEMO_BRANCHES = [
  {
    id: 'demo-branch-tel-aviv',
    name: 'סניף הדגמה – תל אביב מרכז (זמני)',
    address: 'רחוב אבן גבירול 100, תל אביב',
  },
  {
    id: 'demo-branch-haifa',
    name: 'סניף הדגמה – חיפה חוף הכרמל (זמני)',
    address: 'שדרות פלי"ם 20, חיפה',
  },
  {
    id: 'demo-branch-jerusalem',
    name: 'סניף הדגמה – ירושלים תחנה מרכזית (זמני)',
    address: 'רחוב יפו 224, ירושלים',
  },
];

const PROPULSION_LABELS = {
  gasoline: 'בנזין',
  diesel: 'דיזל',
  hybrid: 'היברידי',
  plug_in_hybrid: 'פלאג-אין היברידי',
  electric: 'חשמלי',
};

const RENTAL_MODEL_LABELS = {
  free_floating: 'השכרת רחוב בלבד',
  station_based: 'תחנה קבועה בלבד',
  hybrid: 'היברידי (רחוב + תחנה)',
};

const STATUS_META = {
  preparing: { label: 'בהכנה', className: 'vehicles-status--preparing' },
  available: { label: 'זמין', className: 'vehicles-status--available' },
  rented: { label: 'מושכר', className: 'vehicles-status--rented' },
  maintenance: { label: 'בתחזוקה', className: 'vehicles-status--maintenance' },
  inactive: { label: 'לא פעיל', className: 'vehicles-status--inactive' },
};

/**
 * מחזיר את התאריך והשעה הנוכחיים בישראל (Asia/Jerusalem) לצורך ולידציה ראשונית בצד הלקוח.
 */
export function getIsraelNowParts(nowDate = new Date()) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Jerusalem',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(nowDate);

  const map = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  const dateStr = `${map.year}-${map.month}-${map.day}`;
  const timeStr = `${map.hour}:${map.minute}`;
  return {
    dateStr,
    timeStr,
    dateTimeKey: `${dateStr}T${timeStr}`,
  };
}

export function validateReservationForm(values, availableBranches, israelNow = getIsraelNowParts()) {
  const errors = {};
  const validBranchIds = new Set(availableBranches.map((branch) => branch.id));

  if (!values.pickupBranchId || !validBranchIds.has(values.pickupBranchId)) {
    errors.pickupBranchId = 'נא לבחור סניף איסוף מהרשימה';
  }

  if (!values.pickupDate) {
    errors.pickupDate = 'נא לבחור תאריך איסוף';
  }

  if (!values.pickupTime) {
    errors.pickupTime = 'נא לבחור שעת איסוף';
  }

  if (!values.returnBranchId || !validBranchIds.has(values.returnBranchId)) {
    errors.returnBranchId = 'נא לבחור סניף החזרה מהרשימה';
  }

  if (!values.returnDate) {
    errors.returnDate = 'נא לבחור תאריך החזרה';
  }

  if (!values.returnTime) {
    errors.returnTime = 'נא לבחור שעת החזרה';
  }

  const hasPickupDateTime = Boolean(values.pickupDate && values.pickupTime);
  const hasReturnDateTime = Boolean(values.returnDate && values.returnTime);

  if (hasPickupDateTime) {
    const pickupKey = `${values.pickupDate}T${values.pickupTime}`;
    if (pickupKey < israelNow.dateTimeKey) {
      errors.pickupDate = 'תאריך ושעת האיסוף אינם יכולים להיות בעבר (לפי שעון ישראל)';
    }

    if (hasReturnDateTime) {
      const returnKey = `${values.returnDate}T${values.returnTime}`;
      if (returnKey <= pickupKey) {
        errors.returnDate = 'מועד ההחזרה חייב להיות מאוחר ממועד האיסוף';
      }
    }
  }

  return errors;
}

/**
 * חלונית טופס בקשת שריון רכב (Task 2 — ממשק משתמש וולידציה ראשונית בלבד, ללא שליחה לשרת).
 */
function ReservationRequestModal({ vehicle, categoryName, branches = DEMO_BRANCHES, onClose }) {
  const israelToday = getIsraelNowParts().dateStr;

  const [pickupBranchId, setPickupBranchId] = useState('');
  const [pickupDate, setPickupDate] = useState('');
  const [pickupTime, setPickupTime] = useState('');
  const [returnBranchId, setReturnBranchId] = useState('');
  const [hasCustomReturnBranch, setHasCustomReturnBranch] = useState(false);
  const [returnDate, setReturnDate] = useState('');
  const [returnTime, setReturnTime] = useState('');

  const [fieldErrors, setFieldErrors] = useState({});
  const [formSummaryError, setFormSummaryError] = useState('');
  const [validatedSummary, setValidatedSummary] = useState(null);

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [onClose]);

  if (!vehicle) return null;

  const statusInfo = STATUS_META[vehicle.status] || {
    label: vehicle.status || 'לא ידוע',
    className: 'vehicles-status--inactive',
  };
  const propulsionLabel = PROPULSION_LABELS[vehicle.propulsion_type] || vehicle.propulsion_type || '—';
  const rentalModelLabel = RENTAL_MODEL_LABELS[vehicle.rental_model] || vehicle.rental_model || '—';

  const clearFeedback = () => {
    if (validatedSummary) setValidatedSummary(null);
    if (formSummaryError) setFormSummaryError('');
  };

  const clearFieldError = (fieldKey) => {
    setFieldErrors((prev) => {
      if (!prev[fieldKey]) return prev;
      const next = { ...prev };
      delete next[fieldKey];
      return next;
    });
  };

  const handlePickupBranchChange = (nextId) => {
    setPickupBranchId(nextId);
    clearFieldError('pickupBranchId');
    if (!hasCustomReturnBranch) {
      setReturnBranchId(nextId);
      clearFieldError('returnBranchId');
    }
    clearFeedback();
  };

  const handleReturnBranchChange = (nextId) => {
    setReturnBranchId(nextId);
    setHasCustomReturnBranch(Boolean(nextId));
    clearFieldError('returnBranchId');
    clearFeedback();
  };

  const handleSubmit = (event) => {
    event.preventDefault();

    const values = {
      pickupBranchId,
      pickupDate,
      pickupTime,
      returnBranchId,
      returnDate,
      returnTime,
    };

    const errors = validateReservationForm(values, branches);
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setFormSummaryError('יש לתקן את השדות המסומנים לפני המשך התהליך.');
      setValidatedSummary(null);
      return;
    }

    setFieldErrors({});
    setFormSummaryError('');

    const pickupBranch = branches.find((b) => b.id === pickupBranchId);
    const returnBranch = branches.find((b) => b.id === returnBranchId);

    setValidatedSummary({
      pickupBranchName: pickupBranch ? pickupBranch.name : pickupBranchId,
      returnBranchName: returnBranch ? returnBranch.name : returnBranchId,
      pickupDate,
      pickupTime,
      returnDate,
      returnTime,
    });
  };

  return (
    <div
      className="reservation-modal-backdrop"
      role="presentation"
      onClick={onClose}
    >
      <div
        className="reservation-modal reservation-modal--wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby="reservationModalTitle"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="reservation-modal__header">
          <div>
            <h2 id="reservationModalTitle" className="reservation-modal__title">
              בקשת שריון רכב
            </h2>
            <p className="reservation-modal__subtitle">
              בחירת סניפים ומועדי השכרה עבור הרכב הנבחר
            </p>
          </div>
          <button
            type="button"
            className="btn btn-ghost reservation-modal__close"
            onClick={onClose}
            aria-label="סגור טופס שריון וחזור לרשימה"
          >
            ✕
          </button>
        </div>

        <section className="reservation-vehicle-summary" aria-label="פרטי הרכב שנבחר">
          <div className="reservation-vehicle-summary__top">
            <div>
              <strong className="reservation-vehicle-summary__name">
                {vehicle.make} {vehicle.model}
              </strong>
              <span className="reservation-vehicle-summary__year">שנת ייצור {vehicle.year}</span>
            </div>
            <span className={`vehicles-status-badge ${statusInfo.className}`}>
              {statusInfo.label}
            </span>
          </div>

          <div className="reservation-vehicle-summary__chips">
            <span>קטגוריה: {categoryName || 'לא צוינה'}</span>
            <span>הנעה: {propulsionLabel}</span>
            <span>מודל: {rentalModelLabel}</span>
          </div>
        </section>

        <div className="alert alert--info" role="note" style={{ marginBottom: 16 }}>
          <span>
            סניפי ההדגמה מוצגים באופן זמני לצורך מילוי הטופס. בדיקת הזמינות מול השרת ושמירת בקשת השריון יתווספו בשלב הבא.
          </span>
        </div>

        {formSummaryError && (
          <div className="alert alert--error" role="alert" style={{ marginBottom: 16 }}>
            <span>{formSummaryError}</span>
          </div>
        )}

        {validatedSummary && (
          <div className="alert alert--success" role="status" style={{ marginBottom: 16 }}>
            <div>
              <strong>
                פרטי בקשת השריון מולאו בהצלחה (ולידציה ראשונית תקינה).
              </strong>
              <p style={{ margin: '6px 0 0' }}>
                השלב הבא של בדיקת הזמינות מול השרת ושמירת הבקשה יתווסף בהמשך.
              </p>
              <p style={{ margin: '6px 0 0', fontSize: '0.88rem' }}>
                איסוף: {validatedSummary.pickupBranchName} ({validatedSummary.pickupDate} {validatedSummary.pickupTime}) · החזרה: {validatedSummary.returnBranchName} ({validatedSummary.returnDate} {validatedSummary.returnTime})
              </p>
            </div>
          </div>
        )}

        <form className="payment-form" onSubmit={handleSubmit} noValidate>
          <div className="reservation-form-section">
            <h3 className="reservation-form-section__title">פרטי איסוף</h3>
            <div className="form-field">
              <label className="form-field__label" htmlFor="pickupBranch">
                סניף איסוף
              </label>
              <select
                id="pickupBranch"
                className={`form-field__input ${fieldErrors.pickupBranchId ? 'vehicles-input--error' : ''}`}
                value={pickupBranchId}
                onChange={(e) => handlePickupBranchChange(e.target.value)}
              >
                <option value="">בחר סניף איסוף...</option>
                {branches.map((branch) => (
                  <option key={branch.id} value={branch.id}>
                    {branch.name} — {branch.address}
                  </option>
                ))}
              </select>
              {fieldErrors.pickupBranchId && (
                <span className="form-field__error">{fieldErrors.pickupBranchId}</span>
              )}
            </div>

            <div className="reservation-form-grid">
              <div className="form-field">
                <label className="form-field__label" htmlFor="pickupDate">
                  תאריך איסוף
                </label>
                <input
                  id="pickupDate"
                  type="date"
                  min={israelToday}
                  className={`form-field__input form-field__input--ltr ${fieldErrors.pickupDate ? 'vehicles-input--error' : ''}`}
                  value={pickupDate}
                  onChange={(e) => {
                    setPickupDate(e.target.value);
                    clearFieldError('pickupDate');
                    clearFeedback();
                  }}
                />
                {fieldErrors.pickupDate && (
                  <span className="form-field__error">{fieldErrors.pickupDate}</span>
                )}
              </div>

              <div className="form-field">
                <label className="form-field__label" htmlFor="pickupTime">
                  שעת איסוף
                </label>
                <input
                  id="pickupTime"
                  type="time"
                  className={`form-field__input form-field__input--ltr ${fieldErrors.pickupTime ? 'vehicles-input--error' : ''}`}
                  value={pickupTime}
                  onChange={(e) => {
                    setPickupTime(e.target.value);
                    clearFieldError('pickupTime');
                    clearFieldError('pickupDate');
                    clearFeedback();
                  }}
                />
                {fieldErrors.pickupTime && (
                  <span className="form-field__error">{fieldErrors.pickupTime}</span>
                )}
              </div>
            </div>
          </div>

          <div className="reservation-form-section">
            <h3 className="reservation-form-section__title">פרטי החזרה</h3>
            <div className="form-field">
              <label className="form-field__label" htmlFor="returnBranch">
                סניף החזרה
              </label>
              <select
                id="returnBranch"
                className={`form-field__input ${fieldErrors.returnBranchId ? 'vehicles-input--error' : ''}`}
                value={returnBranchId}
                onChange={(e) => handleReturnBranchChange(e.target.value)}
              >
                <option value="">בחר סניף החזרה...</option>
                {branches.map((branch) => (
                  <option key={branch.id} value={branch.id}>
                    {branch.name} — {branch.address}
                  </option>
                ))}
              </select>
              {fieldErrors.returnBranchId && (
                <span className="form-field__error">{fieldErrors.returnBranchId}</span>
              )}
            </div>

            <div className="reservation-form-grid">
              <div className="form-field">
                <label className="form-field__label" htmlFor="returnDate">
                  תאריך החזרה
                </label>
                <input
                  id="returnDate"
                  type="date"
                  min={pickupDate || israelToday}
                  className={`form-field__input form-field__input--ltr ${fieldErrors.returnDate ? 'vehicles-input--error' : ''}`}
                  value={returnDate}
                  onChange={(e) => {
                    setReturnDate(e.target.value);
                    clearFieldError('returnDate');
                    clearFeedback();
                  }}
                />
                {fieldErrors.returnDate && (
                  <span className="form-field__error">{fieldErrors.returnDate}</span>
                )}
              </div>

              <div className="form-field">
                <label className="form-field__label" htmlFor="returnTime">
                  שעת החזרה
                </label>
                <input
                  id="returnTime"
                  type="time"
                  className={`form-field__input form-field__input--ltr ${fieldErrors.returnTime ? 'vehicles-input--error' : ''}`}
                  value={returnTime}
                  onChange={(e) => {
                    setReturnTime(e.target.value);
                    clearFieldError('returnTime');
                    clearFieldError('returnDate');
                    clearFeedback();
                  }}
                />
                {fieldErrors.returnTime && (
                  <span className="form-field__error">{fieldErrors.returnTime}</span>
                )}
              </div>
            </div>
          </div>

          <div className="reservation-modal__actions reservation-modal__actions--form">
            <button type="submit" className="btn btn-primary">
              המשך
            </button>
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              חזרה לרשימת הרכבים
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default ReservationRequestModal;
