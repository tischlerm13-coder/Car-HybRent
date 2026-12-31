import React, { useEffect, useMemo, useState } from 'react';
import { updateVehicleAssignment } from '../services/vehicleService';

const ASSIGNABLE_STATUSES = new Set(['available', 'preparing']);

/**
 * חלונית שיוך / שינוי שיוך רכב לתחנת אם (Branch) או לאזור פעילות עירוני (Activity Zone).
 */
function VehicleAssignmentModal({
  vehicle,
  branches,
  activityZones,
  isLoadingBranches,
  isLoadingActivityZones,
  branchesError,
  activityZonesError,
  onRetryBranches,
  onRetryActivityZones,
  rentalModelLabels,
  statusMeta,
  authToken,
  onLogout,
  onClose,
  onSaved,
}) {
  const rentalModel = vehicle.rental_model;
  const requiresBranch = rentalModel === 'station_based' || rentalModel === 'hybrid';
  const requiresZone = rentalModel === 'free_floating' || rentalModel === 'hybrid';
  const isAssignable = ASSIGNABLE_STATUSES.has(vehicle.status);

  const activeBranchIds = useMemo(
    () => new Set(branches.map((branch) => branch.id)),
    [branches]
  );
  const activeZoneIds = useMemo(
    () => new Set(activityZones.map((zone) => zone.id)),
    [activityZones]
  );

  const initialBranchId =
    requiresBranch && vehicle.home_branch_id && activeBranchIds.has(vehicle.home_branch_id)
      ? vehicle.home_branch_id
      : '';
  const initialZoneId =
    requiresZone && vehicle.activity_zone_id && activeZoneIds.has(vehicle.activity_zone_id)
      ? vehicle.activity_zone_id
      : '';

  const [selectedBranchId, setSelectedBranchId] = useState(initialBranchId);
  const [selectedZoneId, setSelectedZoneId] = useState(initialZoneId);
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const hasStaleBranch =
    requiresBranch &&
    !isLoadingBranches &&
    !branchesError &&
    Boolean(vehicle.home_branch_id) &&
    !activeBranchIds.has(vehicle.home_branch_id);

  const hasStaleZone =
    requiresZone &&
    !isLoadingActivityZones &&
    !activityZonesError &&
    Boolean(vehicle.activity_zone_id) &&
    !activeZoneIds.has(vehicle.activity_zone_id);

  useEffect(() => {
    setSelectedBranchId(initialBranchId);
    setSelectedZoneId(initialZoneId);
    setFieldErrors({});
    setSubmitError(null);
  }, [vehicle.id, initialBranchId, initialZoneId]);

  useEffect(() => {
    function handleKeyDown(event) {
      if (event.key === 'Escape' && !isSubmitting) {
        onClose();
      }
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isSubmitting, onClose]);

  const currentStatusInfo = statusMeta[vehicle.status] || {
    label: vehicle.status,
    className: 'vehicles-status--inactive',
  };

  const branchesBlocked =
    requiresBranch && (isLoadingBranches || Boolean(branchesError) || branches.length === 0);
  const zonesBlocked =
    requiresZone &&
    (isLoadingActivityZones || Boolean(activityZonesError) || activityZones.length === 0);

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (isSubmitting || !isAssignable) return;

    const errors = {};
    if (requiresBranch) {
      if (!selectedBranchId) {
        errors.home_branch_id = 'יש לבחור תחנת אם פעילה מהרשימה';
      } else if (!activeBranchIds.has(selectedBranchId)) {
        errors.home_branch_id = 'תחנת האם שנבחרה אינה פעילה. יש לבחור תחנה אחרת';
      }
    }
    if (requiresZone) {
      if (!selectedZoneId) {
        errors.activity_zone_id = 'יש לבחור אזור פעילות עירוני פעיל מהרשימה';
      } else if (!activeZoneIds.has(selectedZoneId)) {
        errors.activity_zone_id = 'אזור הפעילות שנבחר אינו פעיל. יש לבחור אזור אחר';
      }
    }

    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setSubmitError(null);
      return;
    }

    setFieldErrors({});
    setSubmitError(null);
    setIsSubmitting(true);

    const payload = {
      home_branch_id: requiresBranch ? selectedBranchId : null,
      activity_zone_id: requiresZone ? selectedZoneId : null,
    };

    try {
      const updatedVehicle = await updateVehicleAssignment(authToken, vehicle.id, payload);
      onSaved(updatedVehicle);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }

      const fallback = 'שמירת השיוך נכשלה. נא לנסות שוב.';
      setSubmitError(err.message || fallback);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="vehicles-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="vehicleAssignmentModalTitle"
      onClick={(event) => {
        if (event.target === event.currentTarget && !isSubmitting) {
          onClose();
        }
      }}
    >
      <div className="vehicles-modal">
        <div className="vehicles-modal__header">
          <div>
            <h2 id="vehicleAssignmentModalTitle" className="vehicles-modal__title">
              שיוך מיקום לרכב
            </h2>
            <p className="vehicles-modal__subtitle">
              בחירת תחנת אם או אזור פעילות עירוני בהתאם למודל ההשכרה של הרכב.
            </p>
          </div>

          <button
            type="button"
            className="btn btn-ghost vehicles-modal__close"
            onClick={onClose}
            disabled={isSubmitting}
            aria-label="סגירת חלונית"
          >
            ✕
          </button>
        </div>

        <div className="vehicles-modal-summary">
          <div className="vehicles-modal-summary__top">
            <div>
              <strong className="vehicles-modal-summary__name">
                {vehicle.make} {vehicle.model}
              </strong>
              <span className="vehicles-modal-summary__year">שנתון {vehicle.year}</span>
            </div>
            <span className="vehicles-plate-badge">{vehicle.license_plate}</span>
          </div>

          <div className="vehicles-modal-summary__chips">
            <span>מודל השכרה: {rentalModelLabels[rentalModel] || rentalModel}</span>
            <span className={`vehicles-status-badge ${currentStatusInfo.className}`}>
              סטטוס: {currentStatusInfo.label}
            </span>
          </div>
        </div>

        {!isAssignable && (
          <div role="alert" className="alert alert--error" style={{ marginBottom: 14 }}>
            <span>
              ניתן לשנות שיוך מיקום רק עבור רכב בסטטוס "זמין" או "בהכנה". כרגע הרכב בסטטוס "
              {currentStatusInfo.label}", ולכן השינוי חסום.
            </span>
          </div>
        )}

        <form className="payment-form" onSubmit={handleSubmit} noValidate>
          <p className="vehicles-form-hint">
            {rentalModel === 'station_based' &&
              'רכב במודל תחנה קבועה בלבד חייב להיות משויך לתחנת אם פעילה.'}
            {rentalModel === 'free_floating' &&
              'רכב במודל השכרת רחוב בלבד חייב להיות משויך לאזור פעילות עירוני פעיל.'}
            {rentalModel === 'hybrid' &&
              'רכב במודל היברידי חייב להיות משויך גם לתחנת אם פעילה וגם לאזור פעילות עירוני פעיל.'}
          </p>

          {requiresBranch && (
            <div className="form-field">
              <label className="form-field__label" htmlFor="assignHomeBranch">
                תחנת אם (חובה)
              </label>
              <select
                id="assignHomeBranch"
                className={`form-field__input ${
                  fieldErrors.home_branch_id ? 'vehicles-input--error' : ''
                }`}
                value={selectedBranchId}
                onChange={(event) => {
                  setSelectedBranchId(event.target.value);
                  if (fieldErrors.home_branch_id) {
                    setFieldErrors((prev) => ({ ...prev, home_branch_id: undefined }));
                  }
                  if (submitError) setSubmitError(null);
                }}
                disabled={isSubmitting || !isAssignable || branchesBlocked}
                aria-invalid={Boolean(fieldErrors.home_branch_id)}
              >
                <option value="">
                  {isLoadingBranches
                    ? 'טוען תחנות אם...'
                    : branches.length === 0
                      ? 'אין תחנות אם פעילות'
                      : 'בחירת תחנת אם'}
                </option>
                {branches.map((branch) => (
                  <option key={branch.id} value={branch.id}>
                    {branch.name}
                    {branch.address ? ` — ${branch.address}` : ''}
                  </option>
                ))}
              </select>
              {hasStaleBranch && (
                <span className="vehicles-field-helper">
                  תחנת האם המשויכת כיום אינה פעילה או אינה זמינה. יש לבחור תחנת אם פעילה חדשה.
                </span>
              )}
              {branchesError && (
                <div className="vehicles-category-notice vehicles-category-notice--error" role="alert">
                  <span>{branchesError}</span>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={onRetryBranches}
                    disabled={isLoadingBranches}
                  >
                    נסה שוב
                  </button>
                </div>
              )}
              {!isLoadingBranches && !branchesError && branches.length === 0 && (
                <div className="vehicles-category-notice" role="status">
                  <span>אין כרגע תחנות אם פעילות במערכת.</span>
                </div>
              )}
              {fieldErrors.home_branch_id && (
                <span className="form-field__error" role="alert">
                  {fieldErrors.home_branch_id}
                </span>
              )}
            </div>
          )}

          {requiresZone && (
            <div className="form-field">
              <label className="form-field__label" htmlFor="assignActivityZone">
                אזור פעילות עירוני (חובה)
              </label>
              <select
                id="assignActivityZone"
                className={`form-field__input ${
                  fieldErrors.activity_zone_id ? 'vehicles-input--error' : ''
                }`}
                value={selectedZoneId}
                onChange={(event) => {
                  setSelectedZoneId(event.target.value);
                  if (fieldErrors.activity_zone_id) {
                    setFieldErrors((prev) => ({ ...prev, activity_zone_id: undefined }));
                  }
                  if (submitError) setSubmitError(null);
                }}
                disabled={isSubmitting || !isAssignable || zonesBlocked}
                aria-invalid={Boolean(fieldErrors.activity_zone_id)}
              >
                <option value="">
                  {isLoadingActivityZones
                    ? 'טוען אזורי פעילות...'
                    : activityZones.length === 0
                      ? 'אין אזורי פעילות פעילים'
                      : 'בחירת אזור פעילות'}
                </option>
                {activityZones.map((zone) => (
                  <option key={zone.id} value={zone.id}>
                    {zone.name}
                    {zone.city ? ` (${zone.city})` : ''}
                  </option>
                ))}
              </select>
              {hasStaleZone && (
                <span className="vehicles-field-helper">
                  אזור הפעילות המשויך כיום אינו פעיל או אינו זמין. יש לבחור אזור פעיל חדש.
                </span>
              )}
              {activityZonesError && (
                <div className="vehicles-category-notice vehicles-category-notice--error" role="alert">
                  <span>{activityZonesError}</span>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={onRetryActivityZones}
                    disabled={isLoadingActivityZones}
                  >
                    נסה שוב
                  </button>
                </div>
              )}
              {!isLoadingActivityZones && !activityZonesError && activityZones.length === 0 && (
                <div className="vehicles-category-notice" role="status">
                  <span>אין כרגע אזורי פעילות פעילים במערכת.</span>
                </div>
              )}
              {fieldErrors.activity_zone_id && (
                <span className="form-field__error" role="alert">
                  {fieldErrors.activity_zone_id}
                </span>
              )}
            </div>
          )}

          {submitError && (
            <div role="alert" className="alert alert--error vehicles-form-error">
              <span>{submitError}</span>
            </div>
          )}

          <div className="form-actions vehicles-modal__actions">
            <button
              type="submit"
              className="btn btn-primary"
              disabled={isSubmitting || !isAssignable || branchesBlocked || zonesBlocked}
            >
              {isSubmitting ? (
                <>
                  <span className="spinner" aria-hidden="true" />
                  שומר שיוך...
                </>
              ) : (
                'שמירת שיוך'
              )}
            </button>

            <button
              type="button"
              className="btn btn-secondary"
              onClick={onClose}
              disabled={isSubmitting}
            >
              ביטול
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default VehicleAssignmentModal;
