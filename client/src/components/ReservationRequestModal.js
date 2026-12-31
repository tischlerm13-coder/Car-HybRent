import React, { useCallback, useEffect, useState } from 'react';
import PricingBreakdownPanel, { formatMoneyIls } from './PricingBreakdownPanel';
import {
  buildIsraelDateTimeString,
  checkVehicleAvailability,
  confirmReservationTerms,
  createReservationRequest,
  fetchPriceBreakdown,
  getActiveBranches,
} from '../services/reservationService';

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
 * חלונית בקשת שריון רכב המחוברת ל-GET /api/branches,
 * POST /api/reservations/check-availability ו-POST /api/reservations.
 */
function ReservationRequestModal({
  vehicle,
  categoryName,
  initialDateRange = null,
  authToken,
  onLogout,
  onClose,
  onReservationSuccess,
  onReservationConflict,
}) {
  const israelToday = getIsraelNowParts().dateStr;

  const [branches, setBranches] = useState([]);
  const [isLoadingBranches, setIsLoadingBranches] = useState(true);
  const [branchesError, setBranchesError] = useState('');

  const [pickupBranchId, setPickupBranchId] = useState('');
  const [pickupDate, setPickupDate] = useState(initialDateRange?.startDate || '');
  const [pickupTime, setPickupTime] = useState(initialDateRange?.startTime || '');
  const [returnBranchId, setReturnBranchId] = useState('');
  const [hasCustomReturnBranch, setHasCustomReturnBranch] = useState(false);
  const [returnDate, setReturnDate] = useState(initialDateRange?.endDate || '');
  const [returnTime, setReturnTime] = useState(initialDateRange?.endTime || '');

  const [fieldErrors, setFieldErrors] = useState({});
  const [formSummaryError, setFormSummaryError] = useState('');

  const [isCheckingAvailability, setIsCheckingAvailability] = useState(false);
  const [availabilityResult, setAvailabilityResult] = useState(null);
  const [availabilityError, setAvailabilityError] = useState('');

  const [priceBreakdown, setPriceBreakdown] = useState(null);
  const [isLoadingPrice, setIsLoadingPrice] = useState(false);
  const [priceError, setPriceError] = useState('');

  const [isSubmittingReservation, setIsSubmittingReservation] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const [createdReservation, setCreatedReservation] = useState(null);
  const [createdMessage, setCreatedMessage] = useState('');

  const [termsAccepted, setTermsAccepted] = useState(false);
  const [isConfirmingTerms, setIsConfirmingTerms] = useState(false);
  const [termsError, setTermsError] = useState('');
  const [termsConfirmed, setTermsConfirmed] = useState(false);

  const isBusy =
    isLoadingBranches ||
    isCheckingAvailability ||
    isLoadingPrice ||
    isSubmittingReservation ||
    isConfirmingTerms;

  const loadBranches = useCallback(async () => {
    setIsLoadingBranches(true);
    setBranchesError('');
    try {
      const activeBranches = await getActiveBranches(authToken);
      setBranches(activeBranches);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setBranchesError(err.message || 'לא ניתן לטעון את רשימת הסניפים כעת');
    } finally {
      setIsLoadingBranches(false);
    }
  }, [authToken, onLogout]);

  useEffect(() => {
    loadBranches();
  }, [loadBranches]);

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (
        event.key === 'Escape' &&
        !isCheckingAvailability &&
        !isSubmittingReservation &&
        !isConfirmingTerms
      ) {
        onClose();
      }
    };

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isCheckingAvailability, isSubmittingReservation, isConfirmingTerms, onClose]);

  if (!vehicle) return null;

  const statusInfo = STATUS_META[vehicle.status] || {
    label: vehicle.status || 'לא ידוע',
    className: 'vehicles-status--inactive',
  };
  const propulsionLabel = PROPULSION_LABELS[vehicle.propulsion_type] || vehicle.propulsion_type || '—';
  const rentalModelLabel = RENTAL_MODEL_LABELS[vehicle.rental_model] || vehicle.rental_model || '—';

  const resetAvailabilityAndSubmitState = () => {
    if (formSummaryError) setFormSummaryError('');
    if (availabilityResult) setAvailabilityResult(null);
    if (availabilityError) setAvailabilityError('');
    if (priceBreakdown) setPriceBreakdown(null);
    if (priceError) setPriceError('');
    if (submitError) setSubmitError('');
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
    resetAvailabilityAndSubmitState();
  };

  const handleReturnBranchChange = (nextId) => {
    setReturnBranchId(nextId);
    setHasCustomReturnBranch(Boolean(nextId));
    clearFieldError('returnBranchId');
    resetAvailabilityAndSubmitState();
  };

  const buildApiPayload = () => ({
    vehicle_id: vehicle.id,
    pickup_branch_id: pickupBranchId,
    return_branch_id: returnBranchId,
    start_datetime: buildIsraelDateTimeString(pickupDate, pickupTime),
    end_datetime: buildIsraelDateTimeString(returnDate, returnTime),
  });

  const loadPriceBreakdown = async () => {
    if (!vehicle || !pickupDate || !pickupTime || !returnDate || !returnTime) {
      return;
    }

    setIsLoadingPrice(true);
    setPriceError('');
    try {
      const breakdown = await fetchPriceBreakdown(authToken, {
        vehicleId: vehicle.id,
        startDatetime: buildIsraelDateTimeString(pickupDate, pickupTime),
        endDatetime: buildIsraelDateTimeString(returnDate, returnTime),
      });
      setPriceBreakdown(breakdown);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setPriceBreakdown(null);
      setPriceError(err.message || 'לא ניתן לחשב את פירוט המחיר כעת');
    } finally {
      setIsLoadingPrice(false);
    }
  };

  const handleCheckAvailability = async (event) => {
    event.preventDefault();
    if (isBusy || createdReservation) return;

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
      setFormSummaryError('יש לתקן את השדות המסומנים לפני בדיקת הזמינות.');
      setAvailabilityResult(null);
      setAvailabilityError('');
      setPriceBreakdown(null);
      setPriceError('');
      return;
    }

    setFieldErrors({});
    setFormSummaryError('');
    setAvailabilityError('');
    setPriceBreakdown(null);
    setPriceError('');
    setSubmitError('');
    setAvailabilityResult(null);
    setIsCheckingAvailability(true);

    try {
      const result = await checkVehicleAvailability(authToken, buildApiPayload());
      setAvailabilityResult(result);

      if (result.is_available) {
        await loadPriceBreakdown();
      } else if (result.reason_code === 'RESERVATION_CONFLICT') {
        const conflictMsg =
          'הרכב כבר נתפס בטווח התאריכים והשעות שנבחר. רשימת הרכבים הזמינים מתעדכנת כעת כדי שתוכל לבחור רכב חלופי.';
        setAvailabilityError(conflictMsg);
        if (onReservationConflict) {
          onReservationConflict({
            vehicle,
            startDate: pickupDate,
            startTime: pickupTime,
            endDate: returnDate,
            endTime: returnTime,
            message: result.message || conflictMsg,
          });
        }
      }
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      if (err.status === 409) {
        const conflictMsg =
          'הרכב כבר נתפס בטווח התאריכים והשעות שנבחר. רשימת הרכבים הזמינים מתעדכנת כעת כדי שתוכל לבחור רכב חלופי.';
        setAvailabilityError(err.message ? `${conflictMsg} (${err.message})` : conflictMsg);
        if (onReservationConflict) {
          onReservationConflict({
            vehicle,
            startDate: pickupDate,
            startTime: pickupTime,
            endDate: returnDate,
            endTime: returnTime,
            message: err.message || conflictMsg,
          });
        }
        return;
      }
      setAvailabilityError(err.message || 'אירעה שגיאה בבדיקת זמינות הרכב');
    } finally {
      setIsCheckingAvailability(false);
    }
  };

  const handleConfirmCreateReservation = async () => {
    if (
      isSubmittingReservation ||
      isCheckingAvailability ||
      !availabilityResult ||
      !availabilityResult.is_available
    ) {
      return;
    }

    setIsSubmittingReservation(true);
    setSubmitError('');

    try {
      const data = await createReservationRequest(authToken, buildApiPayload());
      const reservationObj = data.reservation || {};
      const messageText =
        data.message || 'הבקשה לשריון הרכב נשמרה בהצלחה. השלמת תהליך ההזמנה עדיין בפיתוח.';

      setCreatedReservation(reservationObj);
      setCreatedMessage(messageText);

      if (onReservationSuccess) {
        const currentPickupBranch = branches.find((b) => b.id === pickupBranchId);
        const currentReturnBranch = branches.find((b) => b.id === returnBranchId);
        onReservationSuccess({
          vehicle,
          reservation: reservationObj,
          message: messageText,
          startDate: pickupDate,
          startTime: pickupTime,
          endDate: returnDate,
          endTime: returnTime,
          pickupBranchName: currentPickupBranch ? currentPickupBranch.name : pickupBranchId,
          returnBranchName: currentReturnBranch ? currentReturnBranch.name : returnBranchId,
        });
      }
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      if (err.status === 409) {
        // איפוס בדיקת הזמינות כדי למנוע לחיצה חוזרת על רכב שכבר נתפס במקביל
        setAvailabilityResult(null);
        setPriceBreakdown(null);
        const conflictMsg =
          'הרכב כבר נתפס בטווח התאריכים והשעות שנבחר. רשימת הרכבים הזמינים מתעדכנת כעת כדי שתוכל לבחור רכב חלופי.';
        setSubmitError(err.message ? `${conflictMsg} (${err.message})` : conflictMsg);
        if (onReservationConflict) {
          onReservationConflict({
            vehicle,
            startDate: pickupDate,
            startTime: pickupTime,
            endDate: returnDate,
            endTime: returnTime,
            message: err.message || conflictMsg,
          });
        }
        return;
      }
      setSubmitError(err.message || 'שמירת בקשת השריון נכשלה');
    } finally {
      setIsSubmittingReservation(false);
    }
  };

  const handleConfirmTerms = async () => {
    if (isConfirmingTerms || termsConfirmed || !createdReservation?.id) {
      return;
    }

    if (!termsAccepted) {
      setTermsError('יש לסמן אישור של פירוט המחיר ותנאי התמחור לפני ההמשך.');
      return;
    }

    setIsConfirmingTerms(true);
    setTermsError('');

    try {
      const data = await confirmReservationTerms(authToken, createdReservation.id, true);
      if (data.reservation) {
        setCreatedReservation(data.reservation);
      }
      setTermsConfirmed(true);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setTermsError(err.message || 'אישור תנאי התמחור נכשל');
    } finally {
      setIsConfirmingTerms(false);
    }
  };

  const pickupBranchObj = branches.find((b) => b.id === pickupBranchId);
  const returnBranchObj = branches.find((b) => b.id === returnBranchId);

  return (
    <div
      className="reservation-modal-backdrop"
      role="presentation"
      onClick={() => {
        if (!isCheckingAvailability && !isSubmittingReservation && !isConfirmingTerms) onClose();
      }}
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
            disabled={isCheckingAvailability || isSubmittingReservation || isConfirmingTerms}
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

        {createdReservation ? (
          <div className="reservation-confirmation">
            <div className="alert alert--success" role="status" style={{ marginBottom: 16 }}>
              <div>
                <strong>{createdMessage}</strong>
                <p style={{ margin: '6px 0 0', fontSize: '0.88rem' }}>
                  סטטוס בקשה: {createdReservation.status || 'PENDING_COMPLETION'} (בקשה ראשונית — הרכב הוסר מרשימת החיפוש לטווח זה בסשן הנוכחי).
                </p>
                {createdReservation.id && (
                  <p style={{ margin: '6px 0 0', fontSize: '0.85rem' }}>
                    מזהה שריון: <code dir="ltr">{createdReservation.id}</code>
                  </p>
                )}
                <p style={{ margin: '6px 0 0', fontSize: '0.88rem' }}>
                  איסוף: {pickupBranchObj ? pickupBranchObj.name : pickupBranchId} ({pickupDate} {pickupTime}) · החזרה: {returnBranchObj ? returnBranchObj.name : returnBranchId} ({returnDate} {returnTime})
                </p>
              </div>
            </div>

            <PricingBreakdownPanel
              breakdown={priceBreakdown || createdReservation.pricing_breakdown}
              isLoading={isLoadingPrice}
              error={priceError}
              onRetry={loadPriceBreakdown}
            />

            {termsConfirmed ? (
              <div className="alert alert--success" role="status" style={{ marginTop: 14, marginBottom: 16 }}>
                <div>
                  <strong>תנאי התמחור אושרו בהצלחה!</strong>
                  <p style={{ margin: '4px 0 0', fontSize: '0.88rem' }}>
                    סה&quot;כ מאושר משוער:{' '}
                    {formatMoneyIls(
                      createdReservation.estimated_total ?? priceBreakdown?.total_amount
                    )}
                    {createdReservation.terms_accepted_at && (
                      <>
                        {' '}
                        · אושר בתאריך{' '}
                        {new Date(createdReservation.terms_accepted_at).toLocaleString('he-IL')}
                      </>
                    )}
                  </p>
                </div>
              </div>
            ) : (
              <div className="pricing-terms-box">
                <label className="pricing-terms-checkbox">
                  <input
                    type="checkbox"
                    checked={termsAccepted}
                    onChange={(e) => {
                      setTermsAccepted(e.target.checked);
                      if (termsError) setTermsError('');
                    }}
                    disabled={isConfirmingTerms || !createdReservation.id}
                  />
                  <span>קראתי ואני מאשר/ת את פירוט המחיר ותנאי התמחור</span>
                </label>

                {termsError && (
                  <div className="alert alert--error" role="alert" style={{ marginTop: 10, marginBottom: 0 }}>
                    <span>{termsError}</span>
                  </div>
                )}
              </div>
            )}

            <div className="reservation-modal__actions reservation-modal__actions--form" style={{ marginTop: 14 }}>
              {!termsConfirmed && (
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleConfirmTerms}
                  disabled={!termsAccepted || isConfirmingTerms || !createdReservation.id}
                >
                  {isConfirmingTerms ? (
                    <>
                      <span className="spinner" aria-hidden="true" />
                      מאשר תנאים...
                    </>
                  ) : (
                    'אישור תנאים והמשך'
                  )}
                </button>
              )}

              <button
                type="button"
                className={termsConfirmed ? 'btn btn-primary' : 'btn btn-secondary'}
                onClick={onClose}
                disabled={isConfirmingTerms}
              >
                חזרה לרשימת הרכבים
              </button>
            </div>
          </div>
        ) : (
          <>
            {isLoadingBranches ? (
              <div className="reservation-branches-loading" aria-live="polite">
                <span className="spinner" aria-hidden="true" />
                <span>טוען רשימת סניפים פעילים...</span>
              </div>
            ) : branchesError ? (
              <div className="alert alert--error" role="alert" style={{ marginBottom: 16 }}>
                <div style={{ flex: 1 }}>
                  <p style={{ margin: 0 }}>{branchesError}</p>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    style={{ marginTop: 10 }}
                    onClick={loadBranches}
                  >
                    נסה שוב
                  </button>
                </div>
              </div>
            ) : branches.length === 0 ? (
              <div className="alert alert--warning" role="alert" style={{ marginBottom: 16 }}>
                <span>אין סניפים פעילים זמינים במערכת כרגע.</span>
              </div>
            ) : null}

            {formSummaryError && (
              <div className="alert alert--error" role="alert" style={{ marginBottom: 16 }}>
                <span>{formSummaryError}</span>
              </div>
            )}

            {availabilityError && (
              <div className="alert alert--error" role="alert" style={{ marginBottom: 16 }}>
                <span>{availabilityError}</span>
              </div>
            )}

            {submitError && (
              <div className="alert alert--error" role="alert" style={{ marginBottom: 16 }}>
                <span>{submitError}</span>
              </div>
            )}

            {availabilityResult &&
              !availabilityResult.is_available &&
              availabilityResult.reason_code !== 'RESERVATION_CONFLICT' && (
                <div className="alert alert--error" role="alert" style={{ marginBottom: 16 }}>
                  <div>
                    <strong>הרכב אינו זמין לשריון</strong>
                    <p style={{ margin: '4px 0 0' }}>{availabilityResult.message}</p>
                  </div>
                </div>
              )}

            {availabilityResult && availabilityResult.is_available && (
              <>
                <div className="alert alert--success" role="status" style={{ marginBottom: 14 }}>
                  <div>
                    <strong>{availabilityResult.message}</strong>
                    <p style={{ margin: '4px 0 0', fontSize: '0.88rem' }}>
                      עבור אל פירוט המחיר למטה, ולאחר שמירת בקשת השריון תידרש לאשר את תנאי התמחור.
                    </p>
                  </div>
                </div>

                <div style={{ marginBottom: 16 }}>
                  <PricingBreakdownPanel
                    breakdown={priceBreakdown}
                    isLoading={isLoadingPrice}
                    error={priceError}
                    onRetry={loadPriceBreakdown}
                  />
                </div>
              </>
            )}

            <form className="payment-form" onSubmit={handleCheckAvailability} noValidate>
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
                    disabled={isBusy || Boolean(branchesError) || branches.length === 0}
                  >
                    <option value="">
                      {isLoadingBranches ? 'טוען סניפים...' : 'בחר סניף איסוף...'}
                    </option>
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
                        resetAvailabilityAndSubmitState();
                      }}
                      disabled={isBusy}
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
                        resetAvailabilityAndSubmitState();
                      }}
                      disabled={isBusy}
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
                    disabled={isBusy || Boolean(branchesError) || branches.length === 0}
                  >
                    <option value="">
                      {isLoadingBranches ? 'טוען סניפים...' : 'בחר סניף החזרה...'}
                    </option>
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
                        resetAvailabilityAndSubmitState();
                      }}
                      disabled={isBusy}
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
                        resetAvailabilityAndSubmitState();
                      }}
                      disabled={isBusy}
                    />
                    {fieldErrors.returnTime && (
                      <span className="form-field__error">{fieldErrors.returnTime}</span>
                    )}
                  </div>
                </div>
              </div>

              <div className="reservation-modal__actions reservation-modal__actions--form">
                {availabilityResult && availabilityResult.is_available ? (
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={handleConfirmCreateReservation}
                    disabled={isSubmittingReservation || isCheckingAvailability}
                  >
                    {isSubmittingReservation ? (
                      <>
                        <span className="spinner" aria-hidden="true" />
                        שומר בקשת שריון...
                      </>
                    ) : (
                      'אישור ושליחת בקשת שריון'
                    )}
                  </button>
                ) : (
                  <button
                    type="submit"
                    className="btn btn-primary"
                    disabled={isBusy || Boolean(branchesError) || branches.length === 0}
                  >
                    {isCheckingAvailability ? (
                      <>
                        <span className="spinner" aria-hidden="true" />
                        בודק זמינות...
                      </>
                    ) : (
                      'המשך לבדיקת זמינות'
                    )}
                  </button>
                )}

                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={onClose}
                  disabled={isCheckingAvailability || isSubmittingReservation}
                >
                  חזרה לרשימת הרכבים
                </button>
              </div>
            </form>
          </>
        )}
      </div>
    </div>
  );
}

export default ReservationRequestModal;
