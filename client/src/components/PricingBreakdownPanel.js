import React from 'react';

export function formatMoneyIls(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return '—';
  return `${num.toFixed(2)}\u00A0₪`;
}

function formatDurationHebrew(duration) {
  if (!duration) return '';
  const parts = [];
  if (duration.days > 0) {
    parts.push(duration.days === 1 ? 'יום אחד' : `${duration.days} ימים`);
  }
  if (duration.hours > 0) {
    parts.push(duration.hours === 1 ? 'שעה אחת' : `${duration.hours} שעות`);
  }
  if (duration.minutes > 0) {
    parts.push(duration.minutes === 1 ? 'דקה אחת' : `${duration.minutes} דקות`);
  }
  if (parts.length > 0) {
    return `${parts.join(', ')} (${duration.total_minutes} דקות)`;
  }
  return `${duration.total_minutes} דקות`;
}

/**
 * מציג פירוט שקוף ומלא של מרכיבי המחיר כפי שהתקבלו מ-POST /api/reservations/price-breakdown.
 */
function PricingBreakdownPanel({
  breakdown,
  isLoading,
  error,
  onRetry,
}) {
  if (isLoading) {
    return (
      <section className="pricing-panel" aria-label="טעינת פירוט מחיר">
        <div className="pricing-panel__loading" aria-live="polite">
          <span className="spinner" aria-hidden="true" />
          <span>מחשב פירוט מחיר מלא...</span>
        </div>
      </section>
    );
  }

  if (error) {
    return (
      <section className="pricing-panel" aria-label="שגיאה בטעינת פירוט מחיר">
        <div className="alert alert--error" role="alert" style={{ marginBottom: 0 }}>
          <div style={{ flex: 1 }}>
            <strong>לא ניתן לטעון את פירוט המחיר</strong>
            <p style={{ margin: '4px 0 0' }}>{error}</p>
            {onRetry && (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                style={{ marginTop: 10 }}
                onClick={onRetry}
              >
                נסה שוב
              </button>
            )}
          </div>
        </div>
      </section>
    );
  }

  if (!breakdown) {
    return null;
  }

  const lineItems = Array.isArray(breakdown.line_items) ? breakdown.line_items : [];
  const preVatItems = lineItems.filter((item) => item.code !== 'vat');
  const vatItem = lineItems.find((item) => item.code === 'vat');
  const vatPercent = Math.round(Number(breakdown.vat_rate || 0.18) * 100);
  const vatLabel = vatItem?.label || `מע"מ (${vatPercent}%)`;
  const vatAmount = vatItem ? vatItem.amount : breakdown.vat_amount;

  return (
    <section className="pricing-panel" aria-label="פירוט מרכיבי מחיר">
      <div className="pricing-panel__header">
        <h3 className="pricing-panel__title">פירוט מחיר שקוף</h3>
        {breakdown.duration && (
          <span className="pricing-panel__duration">
            משך: {formatDurationHebrew(breakdown.duration)}
          </span>
        )}
      </div>

      <div className="pricing-table-wrap">
        <table className="pricing-table">
          <thead>
            <tr>
              <th>רכיב</th>
              <th className="pricing-table__amount-col">סכום</th>
            </tr>
          </thead>
          <tbody>
            {preVatItems.map((item) => {
              const amountNum = Number(item.amount);
              const isDiscount = Number.isFinite(amountNum) && amountNum < 0;
              const isZero = Number.isFinite(amountNum) && amountNum === 0;
              const hasQtyAndUnit =
                item.quantity !== null &&
                item.quantity !== undefined &&
                item.unit_price !== null &&
                item.unit_price !== undefined;

              return (
                <tr key={item.code}>
                  <td>
                    <div className="pricing-item__label">{item.label}</div>
                    {(hasQtyAndUnit || item.note) && (
                      <div className="pricing-item__meta">
                        {hasQtyAndUnit && (
                          <span className="pricing-item__qty">
                            {item.quantity} × {formatMoneyIls(item.unit_price)}
                          </span>
                        )}
                        {hasQtyAndUnit && item.note && <span> · </span>}
                        {item.note && <span>{item.note}</span>}
                      </div>
                    )}
                  </td>
                  <td
                    className={`pricing-table__amount ${
                      isDiscount
                        ? 'pricing-table__amount--discount'
                        : isZero
                          ? 'pricing-table__amount--muted'
                          : ''
                    }`}
                  >
                    {formatMoneyIls(item.amount)}
                  </td>
                </tr>
              );
            })}
          </tbody>
          <tfoot>
            <tr className="pricing-table__subtotal-row">
              <td>סיכום ביניים לפני מע&quot;מ</td>
              <td className="pricing-table__amount">
                {formatMoneyIls(breakdown.subtotal_before_vat)}
              </td>
            </tr>
            <tr className="pricing-table__vat-row">
              <td>{vatLabel}</td>
              <td className="pricing-table__amount">{formatMoneyIls(vatAmount)}</td>
            </tr>
            <tr className="pricing-table__total-row">
              <td>סה&quot;כ לתשלום (כולל מע&quot;מ)</td>
              <td className="pricing-table__amount pricing-table__total-amount">
                {formatMoneyIls(breakdown.total_amount)}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>

      {breakdown.rates && (
        <p className="pricing-panel__rates-note">
          תעריפי קטגוריה{breakdown.category_name ? ` (${breakdown.category_name})` : ''}:{' '}
          דקה {formatMoneyIls(breakdown.rates.rate_per_minute)} · שעה{' '}
          {formatMoneyIls(breakdown.rates.rate_per_hour)} · תקרה יומית{' '}
          {formatMoneyIls(breakdown.rates.max_daily_rate)} · ק&quot;מ בפועל{' '}
          {formatMoneyIls(breakdown.rates.rate_per_km)}
        </p>
      )}
    </section>
  );
}

export default PricingBreakdownPanel;
