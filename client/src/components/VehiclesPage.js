import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import AppHeader from './AppHeader';
import { getVehicleCategories } from '../services/vehicleCategoryService';
import { getActiveBranches } from '../services/reservationService';
import { getActiveActivityZones } from '../services/activityZoneService';
import {
  getVehicles,
  createVehicle,
  normalizeLicensePlate,
} from '../services/vehicleService';
import VehicleAssignmentModal from './VehicleAssignmentModal';
import '../styles/vehicles.css';

const MIN_YEAR = 1990;
const MAX_TEXT_LENGTH = 100;
const LICENSE_PLATE_REGEX = /^[0-9]{7,8}$/;

const PROPULSION_OPTIONS = [
  { value: 'gasoline', label: 'בנזין' },
  { value: 'diesel', label: 'דיזל' },
  { value: 'hybrid', label: 'היברידי' },
  { value: 'plug_in_hybrid', label: 'פלאג-אין היברידי' },
  { value: 'electric', label: 'חשמלי' },
];

const RENTAL_MODEL_OPTIONS = [
  { value: 'free_floating', label: 'השכרת רחוב בלבד' },
  { value: 'station_based', label: 'תחנה קבועה בלבד' },
  { value: 'hybrid', label: 'היברידי (רחוב + תחנה)' },
];

const STATUS_META = {
  preparing: { label: 'בהכנה', className: 'vehicles-status--preparing' },
  available: { label: 'זמין', className: 'vehicles-status--available' },
  rented: { label: 'מושכר', className: 'vehicles-status--rented' },
  maintenance: { label: 'בתחזוקה', className: 'vehicles-status--maintenance' },
  inactive: { label: 'לא פעיל', className: 'vehicles-status--inactive' },
};

const PROPULSION_LABELS = Object.fromEntries(
  PROPULSION_OPTIONS.map((option) => [option.value, option.label])
);
const RENTAL_MODEL_LABELS = Object.fromEntries(
  RENTAL_MODEL_OPTIONS.map((option) => [option.value, option.label])
);

const ASSIGNABLE_STATUSES = new Set(['available', 'preparing']);

const EMPTY_FORM_VALUES = {
  license_plate: '',
  make: '',
  model: '',
  year: '',
  category_id: '',
  propulsion_type: '',
  rental_model: '',
  home_branch_id: '',
  activity_zone_id: '',
};

const FIELD_ORDER = [
  'license_plate',
  'make',
  'model',
  'year',
  'category_id',
  'propulsion_type',
  'rental_model',
  'home_branch_id',
  'activity_zone_id',
];

function getMaxAllowedYear() {
  return new Date().getFullYear() + 1;
}

function validateVehicleForm(values, validCategoryIds, validBranchIds, validZoneIds) {
  const errors = {};
  const maxYear = getMaxAllowedYear();

  const rawPlate = String(values.license_plate ?? '');
  const normalizedPlate = normalizeLicensePlate(rawPlate);
  if (!normalizedPlate) {
    errors.license_plate = 'שדה חובה — יש להזין מספר רישוי (7 או 8 ספרות)';
  } else if (!LICENSE_PLATE_REGEX.test(normalizedPlate)) {
    errors.license_plate =
      'מספר הרישוי חייב להכיל 7 או 8 ספרות בלבד (ניתן להזין מקפים או רווחים, ללא אותיות או תווים אחרים)';
  }

  const make = String(values.make ?? '').trim();
  if (!make) {
    errors.make = 'שדה חובה — יש להזין את יצרן הרכב';
  } else if (make.length > MAX_TEXT_LENGTH) {
    errors.make = `יצרן הרכב יכול להכיל עד ${MAX_TEXT_LENGTH} תווים`;
  }

  const model = String(values.model ?? '').trim();
  if (!model) {
    errors.model = 'שדה חובה — יש להזין את דגם הרכב';
  } else if (model.length > MAX_TEXT_LENGTH) {
    errors.model = `דגם הרכב יכול להכיל עד ${MAX_TEXT_LENGTH} תווים`;
  }

  const yearText = String(values.year ?? '').trim();
  if (!yearText) {
    errors.year = 'שדה חובה — יש להזין שנתון';
  } else if (!/^\d+$/.test(yearText)) {
    errors.year = 'שנתון הרכב חייב להיות מספר שלם';
  } else {
    const yearNum = Number(yearText);
    if (!Number.isSafeInteger(yearNum) || yearNum < MIN_YEAR || yearNum > maxYear) {
      errors.year = `שנתון הרכב חייב להיות בין ${MIN_YEAR} ל-${maxYear}`;
    }
  }

  const categoryId = String(values.category_id ?? '').trim();
  if (!categoryId) {
    errors.category_id = 'שדה חובה — יש לבחור קטגוריית רכב';
  } else if (validCategoryIds.size > 0 && !validCategoryIds.has(categoryId)) {
    errors.category_id = 'הקטגוריה שנבחרה אינה קיימת יותר. יש לבחור קטגוריה אחרת';
  }

  if (!PROPULSION_LABELS[values.propulsion_type]) {
    errors.propulsion_type = 'שדה חובה — יש לבחור סוג הנעה';
  }

  if (!RENTAL_MODEL_LABELS[values.rental_model]) {
    errors.rental_model = 'שדה חובה — יש לבחור מודל השכרה';
  }

  const branchId = String(values.home_branch_id ?? '').trim();
  const zoneId = String(values.activity_zone_id ?? '').trim();

  if (values.rental_model === 'station_based' && branchId && validBranchIds.size > 0 && !validBranchIds.has(branchId)) {
    errors.home_branch_id = 'תחנת האם שנבחרה אינה פעילה. יש לבחור תחנה אחרת';
  } else if (values.rental_model === 'free_floating' && zoneId && validZoneIds.size > 0 && !validZoneIds.has(zoneId)) {
    errors.activity_zone_id = 'אזור הפעילות שנבחר אינו פעיל. יש לבחור אזור אחר';
  } else if (values.rental_model === 'hybrid') {
    // ב-hybrid מותר להשאיר את שניהם ריקים בעת קליטה, אך אם בוחרים אחד חובה לבחור גם את השני
    if ((branchId && !zoneId) || (!branchId && zoneId)) {
      if (!branchId) {
        errors.home_branch_id = 'במודל היברידי, אם נבחר אזור פעילות חובה לבחור גם תחנת אם';
      }
      if (!zoneId) {
        errors.activity_zone_id = 'במודל היברידי, אם נבחרה תחנת אם חובה לבחור גם אזור פעילות';
      }
    } else {
      if (branchId && validBranchIds.size > 0 && !validBranchIds.has(branchId)) {
        errors.home_branch_id = 'תחנת האם שנבחרה אינה פעילה. יש לבחור תחנה אחרת';
      }
      if (zoneId && validZoneIds.size > 0 && !validZoneIds.has(zoneId)) {
        errors.activity_zone_id = 'אזור הפעילות שנבחר אינו פעיל. יש לבחור אזור אחר';
      }
    }
  }

  return errors;
}

/**
 * מסך ניהול צי וקליטת רכב חדש המחובר ל-FastAPI ול-Supabase.
 * TODO: להגביל גישה למסך זה לתפקיד מנהל (Admin) כשמערכת התפקידים/RBAC תמומש.
 */
function VehiclesPage({ userEmail, authToken, onLogout }) {
  const [vehicles, setVehicles] = useState([]);
  const [categories, setCategories] = useState([]);
  const [branches, setBranches] = useState([]);
  const [activityZones, setActivityZones] = useState([]);
  const [isLoadingVehicles, setIsLoadingVehicles] = useState(true);
  const [isLoadingCategories, setIsLoadingCategories] = useState(true);
  const [isLoadingBranches, setIsLoadingBranches] = useState(true);
  const [isLoadingActivityZones, setIsLoadingActivityZones] = useState(true);
  const [vehiclesLoadError, setVehiclesLoadError] = useState(null);
  const [categoriesLoadError, setCategoriesLoadError] = useState(null);
  const [branchesLoadError, setBranchesLoadError] = useState(null);
  const [activityZonesLoadError, setActivityZonesLoadError] = useState(null);

  const [assigningVehicle, setAssigningVehicle] = useState(null);

  const [formValues, setFormValues] = useState(EMPTY_FORM_VALUES);
  const [fieldErrors, setFieldErrors] = useState({});
  const [formError, setFormError] = useState(null);
  const [formErrorScrollKey, setFormErrorScrollKey] = useState(0);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [successFeedback, setSuccessFeedback] = useState(null);

  const feedbackRef = useRef(null);
  const formErrorRef = useRef(null);
  const fieldRefs = useRef({});

  const maxAllowedYear = getMaxAllowedYear();

  const categoryNameById = useMemo(() => {
    const map = new Map();
    for (const category of categories) {
      map.set(category.id, category.name);
    }
    return map;
  }, [categories]);

  const validCategoryIds = useMemo(
    () => new Set(categories.map((category) => category.id)),
    [categories]
  );

  const branchNameById = useMemo(() => {
    const map = new Map();
    for (const branch of branches) {
      map.set(branch.id, branch.name);
    }
    return map;
  }, [branches]);

  const validBranchIds = useMemo(
    () => new Set(branches.map((branch) => branch.id)),
    [branches]
  );

  const activityZoneNameById = useMemo(() => {
    const map = new Map();
    for (const zone of activityZones) {
      map.set(zone.id, zone.name);
    }
    return map;
  }, [activityZones]);

  const validZoneIds = useMemo(
    () => new Set(activityZones.map((zone) => zone.id)),
    [activityZones]
  );

  const focusField = useCallback((fieldKey) => {
    const element = fieldRefs.current[fieldKey];
    if (!element) return;
    element.scrollIntoView({ behavior: 'smooth', block: 'center' });
    element.focus({ preventScroll: true });
  }, []);

  const loadVehicles = useCallback(async () => {
    setIsLoadingVehicles(true);
    setVehiclesLoadError(null);
    try {
      const items = await getVehicles(authToken);
      setVehicles(items);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setVehiclesLoadError(err.message || 'אירעה שגיאה בטעינת רשימת הרכבים');
    } finally {
      setIsLoadingVehicles(false);
    }
  }, [authToken, onLogout]);

  const loadCategories = useCallback(async () => {
    setIsLoadingCategories(true);
    setCategoriesLoadError(null);
    try {
      const items = await getVehicleCategories(authToken);
      setCategories(items);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setCategoriesLoadError(err.message || 'אירעה שגיאה בטעינת קטגוריות הרכב');
    } finally {
      setIsLoadingCategories(false);
    }
  }, [authToken, onLogout]);

  const loadBranches = useCallback(async () => {
    setIsLoadingBranches(true);
    setBranchesLoadError(null);
    try {
      const items = await getActiveBranches(authToken);
      setBranches(items);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setBranchesLoadError(err.message || 'אירעה שגיאה בטעינת תחנות האם');
    } finally {
      setIsLoadingBranches(false);
    }
  }, [authToken, onLogout]);

  const loadActivityZones = useCallback(async () => {
    setIsLoadingActivityZones(true);
    setActivityZonesLoadError(null);
    try {
      const items = await getActiveActivityZones(authToken);
      setActivityZones(items);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setActivityZonesLoadError(err.message || 'אירעה שגיאה בטעינת אזורי הפעילות');
    } finally {
      setIsLoadingActivityZones(false);
    }
  }, [authToken, onLogout]);

  useEffect(() => {
    loadVehicles();
    loadCategories();
    loadBranches();
    loadActivityZones();
  }, [loadVehicles, loadCategories, loadBranches, loadActivityZones]);

  useEffect(() => {
    if (!successFeedback) return;
    feedbackRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [successFeedback]);

  useEffect(() => {
    if (!formError || formErrorScrollKey === 0) return;
    formErrorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [formError, formErrorScrollKey]);

  const handleFieldChange = (fieldKey, value) => {
    setFormValues((prev) => {
      const next = { ...prev, [fieldKey]: value };
      if (fieldKey === 'rental_model') {
        if (value === 'station_based') {
          next.activity_zone_id = '';
        } else if (value === 'free_floating') {
          next.home_branch_id = '';
        } else if (!value) {
          next.home_branch_id = '';
          next.activity_zone_id = '';
        }
      }
      return next;
    });
    if (fieldErrors[fieldKey] || fieldKey === 'rental_model') {
      setFieldErrors((prev) => {
        const next = { ...prev };
        delete next[fieldKey];
        if (fieldKey === 'rental_model') {
          delete next.home_branch_id;
          delete next.activity_zone_id;
        }
        return next;
      });
    }
    if (formError) {
      setFormError(null);
    }
  };

  const handleFormSubmit = async (event) => {
    event.preventDefault();
    if (isSubmitting) return;

    const errors = validateVehicleForm(formValues, validCategoryIds, validBranchIds, validZoneIds);
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setFormError(null);
      setSuccessFeedback(null);
      const firstInvalidKey = FIELD_ORDER.find((key) => errors[key]);
      if (firstInvalidKey) {
        focusField(firstInvalidKey);
      }
      return;
    }

    setFieldErrors({});
    setFormError(null);
    setSuccessFeedback(null);
    setIsSubmitting(true);

    try {
      const createdVehicle = await createVehicle(authToken, formValues);
      setFormValues(EMPTY_FORM_VALUES);
      setVehicles((prev) => [
        createdVehicle,
        ...prev.filter((item) => item.id !== createdVehicle.id),
      ]);
      setSuccessFeedback({
        text: `הרכב (${createdVehicle.license_plate} — ${createdVehicle.make} ${createdVehicle.model}) נקלט בהצלחה במצב "בהכנה".`,
        key: Date.now(),
      });
      await loadVehicles();
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }

      const message = err.message || 'קליטת הרכב נכשלה';
      setFormError(message);

      if (err.status === 409) {
        setFieldErrors((prev) => ({
          ...prev,
          license_plate: message,
        }));
        focusField('license_plate');
      } else if (err.status === 404) {
        setFieldErrors((prev) => ({
          ...prev,
          category_id: message,
        }));
        focusField('category_id');
        loadCategories();
      } else {
        setFormErrorScrollKey((prev) => prev + 1);
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResetForm = () => {
    if (isSubmitting) return;
    setFormValues(EMPTY_FORM_VALUES);
    setFieldErrors({});
    setFormError(null);
  };

  const handleAssignmentSaved = (updatedVehicle) => {
    setVehicles((prev) =>
      prev.map((item) => (item.id === updatedVehicle.id ? updatedVehicle : item))
    );
    setAssigningVehicle(null);
    setSuccessFeedback({
      text: `שיוך המיקום עבור הרכב (${updatedVehicle.license_plate} — ${updatedVehicle.make} ${updatedVehicle.model}) עודכן בהצלחה.`,
      key: Date.now(),
    });
  };

  const renderAssignmentCell = (vehicle) => {
    const model = vehicle.rental_model;
    const renderValue = (id, nameMap, isLoading, loadError, missingLabel) => {
      if (!id) {
        return <span className="vehicles-assignment-empty">לא משויך</span>;
      }
      const name = nameMap.get(id);
      if (name) {
        return <span>{name}</span>;
      }
      if (isLoading) {
        return <span className="vehicles-assignment-empty">טוען...</span>;
      }
      if (loadError) {
        return <span className="vehicles-assignment-inactive">לא זמין לטעינה</span>;
      }
      return <span className="vehicles-assignment-inactive">{missingLabel}</span>;
    };

    if (model === 'station_based') {
      return (
        <div className="vehicles-assignment-cell">
          <div className="vehicles-assignment-line">
            <span className="vehicles-assignment-tag">תחנה:</span>
            {renderValue(
              vehicle.home_branch_id,
              branchNameById,
              isLoadingBranches,
              branchesLoadError,
              'תחנה לא פעילה'
            )}
          </div>
        </div>
      );
    }

    if (model === 'free_floating') {
      return (
        <div className="vehicles-assignment-cell">
          <div className="vehicles-assignment-line">
            <span className="vehicles-assignment-tag">אזור:</span>
            {renderValue(
              vehicle.activity_zone_id,
              activityZoneNameById,
              isLoadingActivityZones,
              activityZonesLoadError,
              'אזור לא פעיל'
            )}
          </div>
        </div>
      );
    }

    return (
      <div className="vehicles-assignment-cell">
        <div className="vehicles-assignment-line">
          <span className="vehicles-assignment-tag">תחנה:</span>
          {renderValue(
            vehicle.home_branch_id,
            branchNameById,
            isLoadingBranches,
            branchesLoadError,
            'תחנה לא פעילה'
          )}
        </div>
        <div className="vehicles-assignment-line">
          <span className="vehicles-assignment-tag">אזור:</span>
          {renderValue(
            vehicle.activity_zone_id,
            activityZoneNameById,
            isLoadingActivityZones,
            activityZonesLoadError,
            'אזור לא פעיל'
          )}
        </div>
      </div>
    );
  };

  const categoriesUnavailable =
    isLoadingCategories || Boolean(categoriesLoadError) || categories.length === 0;

  return (
    <div className="app-shell">
      <AppHeader userEmail={userEmail} onLogout={onLogout} />

      <main className="page-container">
        <div className="back-bar">
          <Link to="/" className="btn btn-ghost">
            <span aria-hidden="true">→</span>
            חזרה למרכז השירות
          </Link>
        </div>

        <section className="page-hero">
          <span className="page-hero__eyebrow">ניהול צי · זמנית ללא הגבלת תפקיד</span>
          <h1 className="page-hero__title">ניהול צי וקליטת רכב חדש</h1>
          <p className="page-hero__subtitle">
            קליטת רכבים חדשים למערכת, שיוך לקטגוריות תעריפים ומעקב אחר סטטוס הצי.
          </p>
        </section>

        {successFeedback && (
          <div
            ref={feedbackRef}
            role="alert"
            className="alert alert--success vehicles-feedback-alert"
          >
            <span>{successFeedback.text}</span>
          </div>
        )}

        {/* טופס קליטת רכב חדש */}
        <section className="surface-card vehicles-form-card" aria-label="טופס קליטת רכב חדש">
          <h2 className="surface-card__title">קליטת רכב חדש</h2>

          <form className="payment-form" onSubmit={handleFormSubmit} noValidate>
            <p className="vehicles-form-hint">
              כל השדות הם שדות חובה. הסטטוס ההתחלתי של כל רכב חדש נקבע אוטומטית על ידי השרת ל-<strong>"בהכנה"</strong>.
            </p>

            <div className="vehicles-form-grid">
              <div className="form-field">
                <label className="form-field__label" htmlFor="vehicleLicensePlate">
                  מספר רישוי
                </label>
                <input
                  ref={(el) => {
                    fieldRefs.current.license_plate = el;
                  }}
                  id="vehicleLicensePlate"
                  type="text"
                  inputMode="numeric"
                  className={`form-field__input form-field__input--ltr ${
                    fieldErrors.license_plate ? 'vehicles-input--error' : ''
                  }`}
                  placeholder="12-345-67"
                  value={formValues.license_plate}
                  onChange={(e) => handleFieldChange('license_plate', e.target.value)}
                  disabled={isSubmitting}
                  autoComplete="off"
                  aria-invalid={Boolean(fieldErrors.license_plate)}
                />
                <span className="vehicles-field-helper">
                  7 או 8 ספרות (ניתן להזין עם מקפים או רווחים — יישמרו ספרות בלבד).
                </span>
                {fieldErrors.license_plate && (
                  <span className="form-field__error" role="alert">
                    {fieldErrors.license_plate}
                  </span>
                )}
              </div>

              <div className="form-field">
                <label className="form-field__label" htmlFor="vehicleYear">
                  שנתון
                </label>
                <input
                  ref={(el) => {
                    fieldRefs.current.year = el;
                  }}
                  id="vehicleYear"
                  type="text"
                  inputMode="numeric"
                  maxLength={4}
                  className={`form-field__input form-field__input--ltr ${
                    fieldErrors.year ? 'vehicles-input--error' : ''
                  }`}
                  placeholder={String(new Date().getFullYear())}
                  value={formValues.year}
                  onChange={(e) => handleFieldChange('year', e.target.value)}
                  disabled={isSubmitting}
                  autoComplete="off"
                  aria-invalid={Boolean(fieldErrors.year)}
                />
                <span className="vehicles-field-helper">
                  מספר שלם בין {MIN_YEAR} ל-{maxAllowedYear}.
                </span>
                {fieldErrors.year && (
                  <span className="form-field__error" role="alert">
                    {fieldErrors.year}
                  </span>
                )}
              </div>
            </div>

            <div className="vehicles-form-grid">
              <div className="form-field">
                <label className="form-field__label" htmlFor="vehicleMake">
                  יצרן
                </label>
                <input
                  ref={(el) => {
                    fieldRefs.current.make = el;
                  }}
                  id="vehicleMake"
                  type="text"
                  maxLength={MAX_TEXT_LENGTH}
                  className={`form-field__input ${
                    fieldErrors.make ? 'vehicles-input--error' : ''
                  }`}
                  placeholder="למשל: Toyota, Hyundai, BYD"
                  value={formValues.make}
                  onChange={(e) => handleFieldChange('make', e.target.value)}
                  disabled={isSubmitting}
                  autoComplete="off"
                  aria-invalid={Boolean(fieldErrors.make)}
                />
                {fieldErrors.make && (
                  <span className="form-field__error" role="alert">
                    {fieldErrors.make}
                  </span>
                )}
              </div>

              <div className="form-field">
                <label className="form-field__label" htmlFor="vehicleModel">
                  דגם
                </label>
                <input
                  ref={(el) => {
                    fieldRefs.current.model = el;
                  }}
                  id="vehicleModel"
                  type="text"
                  maxLength={MAX_TEXT_LENGTH}
                  className={`form-field__input ${
                    fieldErrors.model ? 'vehicles-input--error' : ''
                  }`}
                  placeholder="למשל: Corolla Hybrid, Atto 3"
                  value={formValues.model}
                  onChange={(e) => handleFieldChange('model', e.target.value)}
                  disabled={isSubmitting}
                  autoComplete="off"
                  aria-invalid={Boolean(fieldErrors.model)}
                />
                {fieldErrors.model && (
                  <span className="form-field__error" role="alert">
                    {fieldErrors.model}
                  </span>
                )}
              </div>
            </div>

            <div className="vehicles-form-grid--triple">
              <div className="form-field">
                <label className="form-field__label" htmlFor="vehicleCategory">
                  קטגוריה
                </label>
                <select
                  ref={(el) => {
                    fieldRefs.current.category_id = el;
                  }}
                  id="vehicleCategory"
                  className={`form-field__input ${
                    fieldErrors.category_id ? 'vehicles-input--error' : ''
                  }`}
                  value={formValues.category_id}
                  onChange={(e) => handleFieldChange('category_id', e.target.value)}
                  disabled={isSubmitting || categoriesUnavailable}
                  aria-invalid={Boolean(fieldErrors.category_id)}
                >
                  <option value="">
                    {isLoadingCategories
                      ? 'טוען קטגוריות...'
                      : categories.length === 0
                        ? 'אין קטגוריות זמינות'
                        : 'בחירת קטגוריה'}
                  </option>
                  {categories.map((category) => (
                    <option key={category.id} value={category.id}>
                      {category.name}
                    </option>
                  ))}
                </select>
                {fieldErrors.category_id && (
                  <span className="form-field__error" role="alert">
                    {fieldErrors.category_id}
                  </span>
                )}
              </div>

              <div className="form-field">
                <label className="form-field__label" htmlFor="vehiclePropulsion">
                  סוג הנעה
                </label>
                <select
                  ref={(el) => {
                    fieldRefs.current.propulsion_type = el;
                  }}
                  id="vehiclePropulsion"
                  className={`form-field__input ${
                    fieldErrors.propulsion_type ? 'vehicles-input--error' : ''
                  }`}
                  value={formValues.propulsion_type}
                  onChange={(e) => handleFieldChange('propulsion_type', e.target.value)}
                  disabled={isSubmitting}
                  aria-invalid={Boolean(fieldErrors.propulsion_type)}
                >
                  <option value="">בחירת סוג הנעה</option>
                  {PROPULSION_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
                {fieldErrors.propulsion_type && (
                  <span className="form-field__error" role="alert">
                    {fieldErrors.propulsion_type}
                  </span>
                )}
              </div>

              <div className="form-field">
                <label className="form-field__label" htmlFor="vehicleRentalModel">
                  מודל השכרה
                </label>
                <select
                  ref={(el) => {
                    fieldRefs.current.rental_model = el;
                  }}
                  id="vehicleRentalModel"
                  className={`form-field__input ${
                    fieldErrors.rental_model ? 'vehicles-input--error' : ''
                  }`}
                  value={formValues.rental_model}
                  onChange={(e) => handleFieldChange('rental_model', e.target.value)}
                  disabled={isSubmitting}
                  aria-invalid={Boolean(fieldErrors.rental_model)}
                >
                  <option value="">בחירת מודל השכרה</option>
                  {RENTAL_MODEL_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
                {fieldErrors.rental_model && (
                  <span className="form-field__error" role="alert">
                    {fieldErrors.rental_model}
                  </span>
                )}
              </div>
            </div>

            {categoriesLoadError && (
              <div className="vehicles-category-notice vehicles-category-notice--error" role="alert">
                <span>לא ניתן לטעון קטגוריות רכב: {categoriesLoadError}</span>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={loadCategories}
                  disabled={isLoadingCategories}
                >
                  נסה שוב
                </button>
              </div>
            )}

            {!isLoadingCategories && !categoriesLoadError && categories.length === 0 && (
              <div className="vehicles-category-notice" role="status">
                <span>
                  עדיין לא הוגדרו קטגוריות רכב במערכת. יש ליצור לפחות קטגוריה אחת לפני קליטת רכב.
                </span>
                <Link to="/vehicle-categories" className="vehicles-category-notice__link">
                  מעבר לניהול קטגוריות ותעריפים
                </Link>
              </div>
            )}

            {formValues.rental_model && (
              <div className="vehicles-optional-section">
                <p className="vehicles-optional-section__title">
                  שיוך מיקום התחלתי (אופציונלי — ניתן לבצע או לשנות גם לאחר הקליטה)
                </p>

                <div
                  className={
                    formValues.rental_model === 'hybrid'
                      ? 'vehicles-form-grid'
                      : undefined
                  }
                >
                  {(formValues.rental_model === 'station_based' ||
                    formValues.rental_model === 'hybrid') && (
                    <div className="form-field">
                      <label className="form-field__label" htmlFor="createHomeBranch">
                        תחנת אם
                      </label>
                      <select
                        ref={(el) => {
                          fieldRefs.current.home_branch_id = el;
                        }}
                        id="createHomeBranch"
                        className={`form-field__input ${
                          fieldErrors.home_branch_id ? 'vehicles-input--error' : ''
                        }`}
                        value={formValues.home_branch_id}
                        onChange={(e) => handleFieldChange('home_branch_id', e.target.value)}
                        disabled={isSubmitting || isLoadingBranches || Boolean(branchesLoadError)}
                        aria-invalid={Boolean(fieldErrors.home_branch_id)}
                      >
                        <option value="">
                          {isLoadingBranches
                            ? 'טוען תחנות אם...'
                            : 'ללא שיוך כרגע'}
                        </option>
                        {branches.map((branch) => (
                          <option key={branch.id} value={branch.id}>
                            {branch.name}
                          </option>
                        ))}
                      </select>
                      {fieldErrors.home_branch_id && (
                        <span className="form-field__error" role="alert">
                          {fieldErrors.home_branch_id}
                        </span>
                      )}
                    </div>
                  )}

                  {(formValues.rental_model === 'free_floating' ||
                    formValues.rental_model === 'hybrid') && (
                    <div className="form-field">
                      <label className="form-field__label" htmlFor="createActivityZone">
                        אזור פעילות עירוני
                      </label>
                      <select
                        ref={(el) => {
                          fieldRefs.current.activity_zone_id = el;
                        }}
                        id="createActivityZone"
                        className={`form-field__input ${
                          fieldErrors.activity_zone_id ? 'vehicles-input--error' : ''
                        }`}
                        value={formValues.activity_zone_id}
                        onChange={(e) => handleFieldChange('activity_zone_id', e.target.value)}
                        disabled={
                          isSubmitting || isLoadingActivityZones || Boolean(activityZonesLoadError)
                        }
                        aria-invalid={Boolean(fieldErrors.activity_zone_id)}
                      >
                        <option value="">
                          {isLoadingActivityZones
                            ? 'טוען אזורי פעילות...'
                            : 'ללא שיוך כרגע'}
                        </option>
                        {activityZones.map((zone) => (
                          <option key={zone.id} value={zone.id}>
                            {zone.name}
                            {zone.city ? ` (${zone.city})` : ''}
                          </option>
                        ))}
                      </select>
                      {fieldErrors.activity_zone_id && (
                        <span className="form-field__error" role="alert">
                          {fieldErrors.activity_zone_id}
                        </span>
                      )}
                    </div>
                  )}
                </div>
              </div>
            )}

            {formError && (
              <div
                ref={formErrorRef}
                role="alert"
                className="alert alert--error vehicles-form-error"
              >
                <span>{formError}</span>
              </div>
            )}

            <div className="form-actions">
              <button
                type="submit"
                className="btn btn-primary"
                disabled={isSubmitting || categoriesUnavailable}
              >
                {isSubmitting ? (
                  <>
                    <span className="spinner" aria-hidden="true" />
                    קולט רכב...
                  </>
                ) : (
                  'קליטת רכב חדש'
                )}
              </button>

              <button
                type="button"
                className="btn btn-secondary"
                onClick={handleResetForm}
                disabled={isSubmitting}
              >
                ניקוי טופס
              </button>
            </div>
          </form>
        </section>

        {/* טבלת הצי */}
        <section className="surface-card" aria-label="רשימת רכבי הצי">
          <div className="vehicles-toolbar">
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
              <h2 className="surface-card__title vehicles-toolbar__title">
                רכבי הצי
              </h2>
              {!isLoadingVehicles && !vehiclesLoadError && (
                <span className="vehicles-count">
                  {vehicles.length === 1 ? 'רכב 1' : `${vehicles.length} רכבים`}
                </span>
              )}
            </div>

            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                loadVehicles();
                loadCategories();
                loadBranches();
                loadActivityZones();
              }}
              disabled={isLoadingVehicles || isSubmitting}
            >
              רענון רשימה
            </button>
          </div>

          {vehiclesLoadError && (
            <div role="alert" className="alert alert--error">
              <span>{vehiclesLoadError}</span>
            </div>
          )}

          {isLoadingVehicles ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span className="spinner" aria-hidden="true" />
              <span>טוען את רשימת הרכבים...</span>
            </div>
          ) : vehicles.length > 0 ? (
            <div className="vehicles-table-wrap">
              <table className="vehicles-table">
                <thead>
                  <tr>
                    <th>מספר רישוי</th>
                    <th>יצרן</th>
                    <th>דגם</th>
                    <th>שנתון</th>
                    <th>קטגוריה</th>
                    <th>סוג הנעה</th>
                    <th>מודל השכרה</th>
                    <th>שיוך מיקום</th>
                    <th>סטטוס</th>
                    <th className="vehicles-table__actions-col">פעולות</th>
                  </tr>
                </thead>
                <tbody>
                  {vehicles.map((vehicle) => {
                    const statusMeta = STATUS_META[vehicle.status] || {
                      label: vehicle.status,
                      className: 'vehicles-status--inactive',
                    };
                    const categoryLabel =
                      categoryNameById.get(vehicle.category_id) ||
                      (isLoadingCategories ? 'טוען...' : 'קטגוריה לא נמצאה');
                    const isAssignable = ASSIGNABLE_STATUSES.has(vehicle.status);
                    const hasAnyAssignment = Boolean(
                      vehicle.home_branch_id || vehicle.activity_zone_id
                    );

                    return (
                      <tr key={vehicle.id}>
                        <td>
                          <span className="vehicles-plate-badge">{vehicle.license_plate}</span>
                        </td>
                        <td>{vehicle.make}</td>
                        <td>{vehicle.model}</td>
                        <td className="vehicles-year">{vehicle.year}</td>
                        <td>{categoryLabel}</td>
                        <td>{PROPULSION_LABELS[vehicle.propulsion_type] || vehicle.propulsion_type}</td>
                        <td>{RENTAL_MODEL_LABELS[vehicle.rental_model] || vehicle.rental_model}</td>
                        <td>{renderAssignmentCell(vehicle)}</td>
                        <td>
                          <span className={`vehicles-status-badge ${statusMeta.className}`}>
                            {statusMeta.label}
                          </span>
                        </td>
                        <td className="vehicles-table__actions-col">
                          <div className="vehicles-row-action">
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => {
                                setSuccessFeedback(null);
                                setAssigningVehicle(vehicle);
                              }}
                              disabled={!isAssignable}
                              title={
                                isAssignable
                                  ? undefined
                                  : 'ניתן לשנות שיוך רק לרכב בסטטוס זמין או בהכנה'
                              }
                            >
                              {hasAnyAssignment ? 'שינוי שיוך' : 'שיוך מיקום'}
                            </button>
                            {!isAssignable && (
                              <span className="vehicles-lock-hint">זמין/בהכנה בלבד</span>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : !vehiclesLoadError ? (
            <div className="empty-state">
              <p className="empty-state__title">אין עדיין רכבים בצי</p>
              <p className="empty-state__desc">
                מלאו את טופס "קליטת רכב חדש" למעלה כדי להוסיף את הרכב הראשון למערכת.
              </p>
            </div>
          ) : null}
        </section>
      </main>

      {assigningVehicle && (
        <VehicleAssignmentModal
          vehicle={assigningVehicle}
          branches={branches}
          activityZones={activityZones}
          isLoadingBranches={isLoadingBranches}
          isLoadingActivityZones={isLoadingActivityZones}
          branchesError={branchesLoadError}
          activityZonesError={activityZonesLoadError}
          onRetryBranches={loadBranches}
          onRetryActivityZones={loadActivityZones}
          rentalModelLabels={RENTAL_MODEL_LABELS}
          statusMeta={STATUS_META}
          authToken={authToken}
          onLogout={onLogout}
          onClose={() => setAssigningVehicle(null)}
          onSaved={handleAssignmentSaved}
        />
      )}
    </div>
  );
}

export default VehiclesPage;
