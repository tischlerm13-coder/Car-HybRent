import React from 'react';

function formatExpiry(month, year) {
  const mm = String(month).padStart(2, '0');
  const yy = String(year).slice(-2);
  return `${mm}/${yy}`;
}

/**
 * תצוגת אמצעי התשלום השמורים ב-Supabase (סוג כרטיס, 4 ספרות אחרונות ותוקף בלבד).
 */
function PaymentMethodCard({
  paymentMethods,
  isFormOpen,
  isBusy,
  onOpenCreate,
  onOpenEdit,
  onSetDefault,
  onDelete,
}) {
  return (
    <section className="surface-card" aria-label="אמצעי התשלום השמורים">
      <h2 className="surface-card__title">אמצעי התשלום השמורים בחשבונך</h2>

      {paymentMethods.length > 0 ? (
        <div className="payment-list">
          {paymentMethods.map((method) => (
            <div key={method.id} className="payment-item">
              <div className="payment-display" style={{ marginBottom: 0 }}>
                <div className="payment-display__meta">
                  <span className="payment-display__brand">{method.card_brand}</span>
                  <span className="payment-display__number">
                    •••• •••• •••• {method.card_last_four}
                  </span>
                  <span className="payment-display__details">
                    תוקף: {formatExpiry(method.expiry_month, method.expiry_year)}
                  </span>
                </div>

                {method.is_default && (
                  <span className="status-badge status-badge--active">ברירת מחדל</span>
                )}
              </div>

              <div className="payment-item__actions">
                {!method.is_default && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => onSetDefault(method.id)}
                    disabled={isBusy}
                  >
                    הגדר כברירת מחדל
                  </button>
                )}

                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => onOpenEdit(method)}
                  disabled={isBusy}
                >
                  עריכת פרטים
                </button>

                <button
                  type="button"
                  className="btn btn-danger-outline"
                  onClick={() => onDelete(method.id)}
                  disabled={isBusy}
                >
                  מחיקה
                </button>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="empty-state">
          <p className="empty-state__title">לא קיים אמצעי תשלום בחשבונך</p>
          <p className="empty-state__desc">
            טרם נשמר כרטיס אשראי להשכרות עתידיות. ניתן להוסיף אמצעי תשלום כעת.
          </p>
        </div>
      )}

      {!isFormOpen && (
        <div style={{ marginTop: 18 }}>
          <button
            type="button"
            className="btn btn-primary"
            onClick={onOpenCreate}
            disabled={isBusy}
          >
            הוספת אמצעי תשלום
          </button>
        </div>
      )}
    </section>
  );
}

export default PaymentMethodCard;
