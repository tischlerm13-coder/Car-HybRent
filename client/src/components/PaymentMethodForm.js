import React, { useState, useEffect } from 'react';

const CARD_BRANDS = ['Visa', 'Mastercard', 'American Express', 'Isracard', 'Diners'];

function validateForm({ card_brand, card_last_four, expiry_month, expiry_year }) {
  const errors = {};
  const monthNum = Number(expiry_month);
  const yearNum = Number(expiry_year);
  const normalizedYear = yearNum >= 0 && yearNum < 100 ? 2000 + yearNum : yearNum;

  if (!card_brand.trim()) {
    errors.card_brand = 'נא לבחור סוג כרטיס';
  }

  if (!/^\d{4}$/.test(card_last_four)) {
    errors.card_last_four = 'נא להזין בדיוק 4 ספרות אחרונות';
  }

  if (!/^\d{1,2}$/.test(expiry_month) || monthNum < 1 || monthNum > 12) {
    errors.expiry_month = 'חודש לא תקין (01–12)';
  }

  if (!/^\d{2,4}$/.test(expiry_year) || normalizedYear < 2025 || normalizedYear > 2100) {
    errors.expiry_year = 'שנה לא תקינה (לדוגמה 28 או 2028)';
  }

  if (!errors.expiry_month && !errors.expiry_year) {
    const now = new Date();
    const currentYear = now.getFullYear();
    const currentMonth = now.getMonth() + 1;
    if (normalizedYear < currentYear || (normalizedYear === currentYear && monthNum < currentMonth)) {
      errors.expiry_year = 'תוקף הכרטיס שצוין כבר פג';
    }
  }

  return errors;
}

/**
 * טופס הוספה/עדכון של פרטי אמצעי תשלום בטוחים (ללא מספר כרטיס מלא וללא CVV).
 */
function PaymentMethodForm({ initialMethod, isSubmitting, onSubmit, onCancel }) {
  const isEditing = Boolean(initialMethod);

  const [cardBrand, setCardBrand] = useState(initialMethod?.card_brand || 'Visa');
  const [cardLastFour, setCardLastFour] = useState(initialMethod?.card_last_four || '');
  const [expiryMonth, setExpiryMonth] = useState(
    initialMethod ? String(initialMethod.expiry_month).padStart(2, '0') : ''
  );
  const [expiryYear, setExpiryYear] = useState(
    initialMethod ? String(initialMethod.expiry_year).slice(-2) : ''
  );
  const [isDefault, setIsDefault] = useState(
    initialMethod ? Boolean(initialMethod.is_default) : true
  );
  const [fieldErrors, setFieldErrors] = useState({});

  useEffect(() => {
    setCardBrand(initialMethod?.card_brand || 'Visa');
    setCardLastFour(initialMethod?.card_last_four || '');
    setExpiryMonth(initialMethod ? String(initialMethod.expiry_month).padStart(2, '0') : '');
    setExpiryYear(initialMethod ? String(initialMethod.expiry_year).slice(-2) : '');
    setIsDefault(initialMethod ? Boolean(initialMethod.is_default) : true);
    setFieldErrors({});
  }, [initialMethod]);

  const handleFormSubmit = async (event) => {
    event.preventDefault();
    if (isSubmitting) return;

    const rawValues = {
      card_brand: cardBrand,
      card_last_four: cardLastFour,
      expiry_month: expiryMonth,
      expiry_year: expiryYear,
      is_default: isDefault,
    };

    const errors = validateForm(rawValues);
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }

    setFieldErrors({});
    await onSubmit(rawValues);
  };

  return (
    <section className="surface-card" aria-label="טופס אמצעי תשלום">
      <h2 className="surface-card__title">
        {isEditing ? 'עדכון פרטי אמצעי תשלום' : 'הוספת אמצעי תשלום חדש'}
      </h2>

      <form className="payment-form" onSubmit={handleFormSubmit} noValidate>
        <div className="mock-notice">
          מטעמי אבטחה ולפני חיבור ספק סליקה, נשמרים אך ורק סוג הכרטיס, 4 ספרות אחרונות ותוקף (אין להזין מספר כרטיס מלא או CVV).
        </div>

        <div className="form-grid">
          <div className="form-field">
            <label className="form-field__label" htmlFor="cardBrand">
              סוג הכרטיס
            </label>
            <select
              id="cardBrand"
              className="form-field__input"
              value={cardBrand}
              onChange={(e) => setCardBrand(e.target.value)}
              disabled={isSubmitting}
            >
              {CARD_BRANDS.map((brand) => (
                <option key={brand} value={brand}>
                  {brand}
                </option>
              ))}
            </select>
            {fieldErrors.card_brand && (
              <span className="form-field__error">{fieldErrors.card_brand}</span>
            )}
          </div>

          <div className="form-field">
            <label className="form-field__label" htmlFor="cardLastFour">
              4 ספרות אחרונות
            </label>
            <input
              id="cardLastFour"
              type="text"
              inputMode="numeric"
              maxLength={4}
              className="form-field__input form-field__input--ltr"
              placeholder="4242"
              value={cardLastFour}
              onChange={(e) => setCardLastFour(e.target.value.replace(/\D/g, '').slice(0, 4))}
              disabled={isSubmitting}
              autoComplete="off"
            />
            {fieldErrors.card_last_four && (
              <span className="form-field__error">{fieldErrors.card_last_four}</span>
            )}
          </div>
        </div>

        <div className="form-grid">
          <div className="form-field">
            <label className="form-field__label" htmlFor="expiryMonth">
              חודש תפוגה (MM)
            </label>
            <input
              id="expiryMonth"
              type="text"
              inputMode="numeric"
              maxLength={2}
              className="form-field__input form-field__input--ltr"
              placeholder="08"
              value={expiryMonth}
              onChange={(e) => setExpiryMonth(e.target.value.replace(/\D/g, '').slice(0, 2))}
              disabled={isSubmitting}
              autoComplete="off"
            />
            {fieldErrors.expiry_month && (
              <span className="form-field__error">{fieldErrors.expiry_month}</span>
            )}
          </div>

          <div className="form-field">
            <label className="form-field__label" htmlFor="expiryYear">
              שנת תפוגה (YY)
            </label>
            <input
              id="expiryYear"
              type="text"
              inputMode="numeric"
              maxLength={4}
              className="form-field__input form-field__input--ltr"
              placeholder="28"
              value={expiryYear}
              onChange={(e) => setExpiryYear(e.target.value.replace(/\D/g, '').slice(0, 4))}
              disabled={isSubmitting}
              autoComplete="off"
            />
            {fieldErrors.expiry_year && (
              <span className="form-field__error">{fieldErrors.expiry_year}</span>
            )}
          </div>
        </div>

        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={isDefault}
            onChange={(e) => setIsDefault(e.target.checked)}
            disabled={isSubmitting}
          />
          <span>הגדר כאמצעי התשלום המועדף (ברירת מחדל)</span>
        </label>

        <div className="form-actions">
          <button type="submit" className="btn btn-primary" disabled={isSubmitting}>
            {isSubmitting ? (
              <>
                <span className="spinner" aria-hidden="true" />
                שומר נתונים...
              </>
            ) : isEditing ? (
              'שמירת שינויים'
            ) : (
              'שמירת אמצעי תשלום'
            )}
          </button>

          <button
            type="button"
            className="btn btn-secondary"
            onClick={onCancel}
            disabled={isSubmitting}
          >
            ביטול
          </button>
        </div>
      </form>
    </section>
  );
}

export default PaymentMethodForm;
