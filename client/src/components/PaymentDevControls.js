import React from 'react';

/**
 * סרגל בקרה למפתחים בלבד לבדיקת תרחישי הצלחה/כישלון ומצבי תצוגה בהדמיה.
 * אינו מרונדר בבניית production ולכן לא נחשף למשתמשי קצה רגילים.
 */
function PaymentDevControls({
  simulatedOutcome,
  onOutcomeChange,
  onSeedDemoCard,
  onClearCard,
  disabled,
}) {
  if (process.env.NODE_ENV === 'production') {
    return null;
  }

  return (
    <aside className="dev-panel" aria-label="כלי בדיקה למפתחים">
      <div className="dev-panel__header">
        <h3 className="dev-panel__title">סביבת בדיקה למפתחים (Mock Payment)</h3>
        <span className="dev-panel__badge">DEV ONLY</span>
      </div>

      <div className="dev-panel__controls">
        <div className="dev-radio-group" role="radiogroup" aria-label="תרחיש עדכון מדומה">
          <span>תרחיש עדכון:</span>
          <label className="dev-radio-label">
            <input
              type="radio"
              name="mockOutcome"
              value="success"
              checked={simulatedOutcome === 'success'}
              onChange={() => onOutcomeChange('success')}
              disabled={disabled}
            />
            הצלחה (Success)
          </label>
          <label className="dev-radio-label">
            <input
              type="radio"
              name="mockOutcome"
              value="failure"
              checked={simulatedOutcome === 'failure'}
              onChange={() => onOutcomeChange('failure')}
              disabled={disabled}
            />
            כישלון (Failure)
          </label>
        </div>

        <div className="dev-panel__actions">
          <button
            type="button"
            className="btn-dev"
            onClick={onSeedDemoCard}
            disabled={disabled}
          >
            טען כרטיס הדגמה (Visa 4242)
          </button>
          <button
            type="button"
            className="btn-dev"
            onClick={onClearCard}
            disabled={disabled}
          >
            אפס למצב ללא כרטיס
          </button>
        </div>
      </div>
    </aside>
  );
}

export default PaymentDevControls;
