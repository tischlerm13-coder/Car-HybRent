import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import AppHeader from './AppHeader';
import {
  getVehicleCategories,
  createVehicleCategory,
  updateVehicleCategory,
  deleteVehicleCategory,
} from '../services/vehicleCategoryService';
import '../styles/vehicleCategories.css';

const MAX_RATE_VALUE = 99999999.99;

const EMPTY_FORM_VALUES = {
  name: '',
  rate_per_minute: '',
  rate_per_hour: '',
  max_daily_rate: '',
  rate_per_km: '',
};

const RATE_FIELDS = [
  { key: 'rate_per_minute', label: 'תעריף דקה', placeholder: '1.50' },
  { key: 'rate_per_hour', label: 'תעריף שעה', placeholder: '45.00' },
  { key: 'max_daily_rate', label: 'תעריף יומי מקסימלי', placeholder: '220.00' },
  { key: 'rate_per_km', label: 'תעריף לק"מ', placeholder: '0.85' },
];

const FIELD_ORDER = ['name', ...RATE_FIELDS.map((field) => field.key)];

function normalizeCategoryName(rawName) {
  return String(rawName ?? '').trim().replace(/\s+/g, ' ');
}

function formatCurrency(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return '—';
  return `${num.toFixed(2)}\u00A0₪`;
}

function validateRateValue(rawValue) {
  const text = String(rawValue ?? '').trim();

  if (!text) {
    return 'שדה חובה — יש להזין סכום';
  }

  if (text.startsWith('-')) {
    return 'לא ניתן להזין ערך שלילי (יש להזין 0 ומעלה)';
  }

  if (!/^\d+(\.\d+)?$/.test(text)) {
    return 'יש להזין מספר תקין (ספרות ונקודה עשרונית בלבד)';
  }

  const decimalPart = text.split('.')[1];
  if (decimalPart && decimalPart.length > 2) {
    return 'ניתן להזין עד 2 ספרות אחרי הנקודה העשרונית';
  }

  const num = Number(text);
  if (!Number.isFinite(num)) {
    return 'יש להזין מספר סופי תקין';
  }

  if (num < 0) {
    return 'לא ניתן להזין ערך שלילי (יש להזין 0 ומעלה)';
  }

  if (num > MAX_RATE_VALUE) {
    return 'הסכום חורג מהטווח המותר (עד 99,999,999.99)';
  }

  return null;
}

function validateCategoryForm(values) {
  const errors = {};

  if (!normalizeCategoryName(values.name)) {
    errors.name = 'שדה חובה — יש להזין שם קטגוריה';
  }

  for (const field of RATE_FIELDS) {
    const fieldError = validateRateValue(values[field.key]);
    if (fieldError) {
      errors[field.key] = fieldError;
    }
  }

  return errors;
}

function toFormValues(category) {
  return {
    name: category.name ?? '',
    rate_per_minute: String(category.rate_per_minute ?? ''),
    rate_per_hour: String(category.rate_per_hour ?? ''),
    max_daily_rate: String(category.max_daily_rate ?? ''),
    rate_per_km: String(category.rate_per_km ?? ''),
  };
}

/**
 * מסך ניהול קטגוריות רכב ותעריפי בסיס המחובר ל-FastAPI ול-Supabase.
 * TODO: להגביל גישה למסך זה לתפקיד מנהל (Admin) כשמערכת התפקידים/RBAC תמומש.
 */
function VehicleCategoriesPage({ userEmail, authToken, onLogout }) {
  const [categories, setCategories] = useState([]);
  const [isInitialLoading, setIsInitialLoading] = useState(true);
  const [isFormOpen, setIsFormOpen] = useState(false);
  const [formOpenCount, setFormOpenCount] = useState(0);
  const [editingCategory, setEditingCategory] = useState(null);
  const [formValues, setFormValues] = useState(EMPTY_FORM_VALUES);
  const [fieldErrors, setFieldErrors] = useState({});
  const [formError, setFormError] = useState(null);
  const [formErrorScrollKey, setFormErrorScrollKey] = useState(0);
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const [isBusy, setIsBusy] = useState(false);
  const [feedback, setFeedback] = useState(null); // { type: 'success' | 'error', text: string, key?: number }

  const feedbackRef = useRef(null);
  const formSectionRef = useRef(null);
  const formErrorRef = useRef(null);
  const nameInputRef = useRef(null);
  const fieldRefs = useRef({});

  const focusField = useCallback((fieldKey) => {
    const element = fieldKey === 'name' ? nameInputRef.current : fieldRefs.current[fieldKey];
    if (!element) return;
    element.scrollIntoView({ behavior: 'smooth', block: 'center' });
    element.focus({ preventScroll: true });
  }, []);

  const loadCategories = useCallback(async () => {
    const items = await getVehicleCategories(authToken);
    setCategories(items);
  }, [authToken]);

  useEffect(() => {
    let isMounted = true;

    async function init() {
      setIsInitialLoading(true);
      try {
        const items = await getVehicleCategories(authToken);
        if (isMounted) {
          setCategories(items);
        }
      } catch (err) {
        if (!isMounted) return;
        if (err.status === 401) {
          onLogout();
          return;
        }
        setFeedback({
          type: 'error',
          text: err.message || 'אירעה שגיאה בטעינת קטגוריות הרכב',
          key: Date.now(),
        });
      } finally {
        if (isMounted) {
          setIsInitialLoading(false);
        }
      }
    }

    init();
    return () => {
      isMounted = false;
    };
  }, [authToken, onLogout]);

  // גלילה חלקה לטופס והעברת פוקוס לשדה השם בכל פתיחה או מעבר לעריכה
  useEffect(() => {
    if (!isFormOpen || formOpenCount === 0) return;
    formSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    nameInputRef.current?.focus({ preventScroll: true });
  }, [isFormOpen, formOpenCount]);

  // גלילה חלקה להודעת האישור/שגיאה העליונה לאחר פעולה מוצלחת או שגיאת טעינה/מחיקה
  useEffect(() => {
    if (!feedback || feedback.type !== 'success') return;
    feedbackRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [feedback]);

  // גלילה חלקה להודעת השגיאה בתוך הטופס (כאשר אינה שגיאת כפילות 409 שבה הפוקוס עובר לשדה השם)
  useEffect(() => {
    if (!formError || formErrorScrollKey === 0) return;
    formErrorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [formError, formErrorScrollKey]);

  const handleOpenCreate = () => {
    setFeedback(null);
    setFormError(null);
    setConfirmDeleteId(null);
    setEditingCategory(null);
    setFormValues(EMPTY_FORM_VALUES);
    setFieldErrors({});
    setIsFormOpen(true);
    setFormOpenCount((prev) => prev + 1);
  };

  const handleOpenEdit = (category) => {
    setFeedback(null);
    setFormError(null);
    setConfirmDeleteId(null);
    setEditingCategory(category);
    setFormValues(toFormValues(category));
    setFieldErrors({});
    setIsFormOpen(true);
    setFormOpenCount((prev) => prev + 1);
  };

  const handleCancelForm = () => {
    if (isBusy) return;
    setIsFormOpen(false);
    setEditingCategory(null);
    setFormValues(EMPTY_FORM_VALUES);
    setFieldErrors({});
    setFormError(null);
  };

  const handleFieldChange = (fieldKey, value) => {
    setFormValues((prev) => ({ ...prev, [fieldKey]: value }));
    if (fieldErrors[fieldKey]) {
      setFieldErrors((prev) => {
        const next = { ...prev };
        delete next[fieldKey];
        return next;
      });
    }
    if (formError) {
      setFormError(null);
    }
  };

  const handleFormSubmit = async (event) => {
    event.preventDefault();
    if (isBusy) return;

    const normalizedValues = {
      ...formValues,
      name: normalizeCategoryName(formValues.name),
    };

    const errors = validateCategoryForm(normalizedValues);
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setFormError(null);
      setFeedback(null);
      const firstInvalidKey = FIELD_ORDER.find((key) => errors[key]);
      if (firstInvalidKey) {
        focusField(firstInvalidKey);
      }
      return;
    }

    setFormValues((prev) => ({ ...prev, name: normalizedValues.name }));
    setFieldErrors({});
    setFormError(null);
    setIsBusy(true);
    setFeedback(null);

    try {
      const savedCategory = editingCategory
        ? await updateVehicleCategory(authToken, editingCategory.id, normalizedValues)
        : await createVehicleCategory(authToken, normalizedValues);

      await loadCategories();
      setIsFormOpen(false);
      setEditingCategory(null);
      setFormValues(EMPTY_FORM_VALUES);
      setFormError(null);
      setFeedback({
        type: 'success',
        text: editingCategory
          ? `תעריפי הקטגוריה "${savedCategory.name}" עודכנו בהצלחה`
          : `קטגוריית הרכב "${savedCategory.name}" נוספה בהצלחה`,
        key: Date.now(),
      });
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }

      const message =
        err.message ||
        (editingCategory ? 'עדכון קטגוריית הרכב נכשל' : 'שמירת קטגוריית הרכב נכשלה');

      // השגיאה מוצגת בתוך הטופס בלבד (ללא כפילות של באנר אדום בראש העמוד)
      setFormError(message);

      if (err.status === 409) {
        setFieldErrors((prev) => ({ ...prev, name: message }));
        focusField('name');
      } else {
        setFormErrorScrollKey((prev) => prev + 1);
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleDeleteConfirm = async (category) => {
    if (isBusy) return;

    setIsBusy(true);
    setFeedback(null);

    try {
      await deleteVehicleCategory(authToken, category.id);
      await loadCategories();
      setConfirmDeleteId(null);
      if (editingCategory && editingCategory.id === category.id) {
        setIsFormOpen(false);
        setEditingCategory(null);
        setFormValues(EMPTY_FORM_VALUES);
        setFieldErrors({});
        setFormError(null);
      }
      setFeedback({
        type: 'success',
        text: `קטגוריית הרכב "${category.name}" נמחקה בהצלחה`,
        key: Date.now(),
      });
    } catch (err) {
      setConfirmDeleteId(null);
      if (err.status === 401) {
        onLogout();
        return;
      }
      setFeedback({
        type: 'error',
        text: err.message || 'מחיקת קטגוריית הרכב נכשלה',
        key: Date.now(),
      });
    } finally {
      setIsBusy(false);
    }
  };

  const isEditing = Boolean(editingCategory);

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
          <span className="page-hero__eyebrow">ניהול מחירונים · זמנית ללא הגבלת תפקיד</span>
          <h1 className="page-hero__title">ניהול קטגוריות רכב ותעריפים</h1>
          <p className="page-hero__subtitle">
            צפייה, הוספה, עדכון ומחיקה של קטגוריות רכב ותעריפי הבסיס שלהן במסד הנתונים.
          </p>
        </section>

        {feedback && (
          <div
            ref={feedbackRef}
            role="alert"
            className={`alert categories-feedback-alert ${
              feedback.type === 'success' ? 'alert--success' : 'alert--error'
            }`}
          >
            <span>{feedback.text}</span>
          </div>
        )}

        {isInitialLoading ? (
          <section className="surface-card">
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span className="spinner" aria-hidden="true" />
              <span>טוען קטגוריות רכב ותעריפים...</span>
            </div>
          </section>
        ) : (
          <>
            <section className="surface-card" aria-label="טבלת קטגוריות רכב ותעריפים">
              <div className="categories-toolbar">
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                  <h2 className="surface-card__title categories-toolbar__title">
                    מחירון קטגוריות פעיל
                  </h2>
                  <span className="categories-count">
                    {categories.length === 1 ? 'קטגוריה 1' : `${categories.length} קטגוריות`}
                  </span>
                </div>

                {!isFormOpen && (
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={handleOpenCreate}
                    disabled={isBusy}
                  >
                    + הוספת קטגוריה חדשה
                  </button>
                )}
              </div>

              {categories.length > 0 ? (
                <div className="categories-table-wrap">
                  <table className="categories-table">
                    <thead>
                      <tr>
                        <th>שם הקטגוריה</th>
                        <th>תעריף דקה</th>
                        <th>תעריף שעה</th>
                        <th>תעריף יומי מקסימלי</th>
                        <th>תעריף לק"מ</th>
                        <th className="categories-table__actions-col">פעולות</th>
                      </tr>
                    </thead>
                    <tbody>
                      {categories.map((category) => {
                        const isConfirmingDelete = confirmDeleteId === category.id;
                        const isBeingEdited = editingCategory && editingCategory.id === category.id;

                        return (
                          <tr
                            key={category.id}
                            className={isBeingEdited ? 'categories-table__row--editing' : undefined}
                          >
                            <td className="categories-table__name">{category.name}</td>
                            <td className="categories-table__rate">
                              {formatCurrency(category.rate_per_minute)}
                            </td>
                            <td className="categories-table__rate">
                              {formatCurrency(category.rate_per_hour)}
                            </td>
                            <td className="categories-table__rate">
                              {formatCurrency(category.max_daily_rate)}
                            </td>
                            <td className="categories-table__rate">
                              {formatCurrency(category.rate_per_km)}
                            </td>
                            <td className="categories-table__actions-col">
                              {isConfirmingDelete ? (
                                <div
                                  className="categories-confirm-box"
                                  role="group"
                                  aria-label={`אישור מחיקת ${category.name}`}
                                >
                                  <span className="categories-confirm-box__text">למחוק?</span>
                                  <button
                                    type="button"
                                    className="btn btn-danger btn-sm"
                                    onClick={() => handleDeleteConfirm(category)}
                                    disabled={isBusy}
                                  >
                                    {isBusy ? 'מוחק...' : 'אישור'}
                                  </button>
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-sm"
                                    onClick={() => setConfirmDeleteId(null)}
                                    disabled={isBusy}
                                  >
                                    ביטול
                                  </button>
                                </div>
                              ) : (
                                <div className="categories-row-actions">
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-sm"
                                    onClick={() => handleOpenEdit(category)}
                                    disabled={isBusy}
                                  >
                                    עריכה
                                  </button>
                                  <button
                                    type="button"
                                    className="btn btn-danger-outline btn-sm"
                                    onClick={() => {
                                      setFeedback(null);
                                      setConfirmDeleteId(category.id);
                                    }}
                                    disabled={isBusy}
                                  >
                                    מחיקה
                                  </button>
                                </div>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="empty-state">
                  <p className="empty-state__title">אין עדיין קטגוריות רכב במערכת</p>
                  <p className="empty-state__desc">
                    לחצו על "הוספת קטגוריה חדשה" כדי להגדיר קטגוריה ותעריפי בסיס.
                  </p>
                </div>
              )}
            </section>

            {isFormOpen && (
              <section
                ref={formSectionRef}
                className="surface-card categories-form-card"
                aria-label="טופס קטגוריית רכב"
              >
                <div className="categories-form-header">
                  <h2 className="surface-card__title">
                    {isEditing
                      ? `עריכת קטגוריה: ${editingCategory.name}`
                      : 'הוספת קטגוריית רכב חדשה'}
                  </h2>
                </div>

                <form className="payment-form" onSubmit={handleFormSubmit} noValidate>
                  <p className="categories-form-hint">
                    כל השדות הם שדות חובה. יש להזין סכומים בשקלים (₪), 0 ומעלה, ועד 2 ספרות אחרי הנקודה העשרונית.
                  </p>

                  <div className="form-field">
                    <label className="form-field__label" htmlFor="categoryName">
                      שם הקטגוריה
                    </label>
                    <input
                      ref={nameInputRef}
                      id="categoryName"
                      type="text"
                      className={`form-field__input ${fieldErrors.name ? 'categories-input--error' : ''}`}
                      placeholder="למשל: מיני, משפחתי, יוקרה, חשמלי"
                      value={formValues.name}
                      onChange={(e) => handleFieldChange('name', e.target.value)}
                      disabled={isBusy}
                      autoComplete="off"
                      aria-invalid={Boolean(fieldErrors.name)}
                    />
                    {fieldErrors.name && (
                      <span className="form-field__error" role="alert">
                        {fieldErrors.name}
                      </span>
                    )}
                  </div>

                  <div className="form-grid">
                    {RATE_FIELDS.map((field) => (
                      <div key={field.key} className="form-field">
                        <label className="form-field__label" htmlFor={field.key}>
                          {field.label}
                        </label>
                        <div className="categories-rate-wrapper">
                          <span className="categories-rate-currency" aria-hidden="true">
                            ₪
                          </span>
                          <input
                            ref={(el) => {
                              fieldRefs.current[field.key] = el;
                            }}
                            id={field.key}
                            type="text"
                            inputMode="decimal"
                            className={`form-field__input form-field__input--ltr ${
                              fieldErrors[field.key] ? 'categories-input--error' : ''
                            }`}
                            placeholder={field.placeholder}
                            value={formValues[field.key]}
                            onChange={(e) => handleFieldChange(field.key, e.target.value)}
                            disabled={isBusy}
                            autoComplete="off"
                            aria-invalid={Boolean(fieldErrors[field.key])}
                          />
                        </div>
                        {fieldErrors[field.key] && (
                          <span className="form-field__error" role="alert">
                            {fieldErrors[field.key]}
                          </span>
                        )}
                      </div>
                    ))}
                  </div>

                  {formError && (
                    <div
                      ref={formErrorRef}
                      role="alert"
                      className="alert alert--error categories-form-error"
                    >
                      <span>{formError}</span>
                    </div>
                  )}

                  <div className="form-actions">
                    <button type="submit" className="btn btn-primary" disabled={isBusy}>
                      {isBusy ? (
                        <>
                          <span className="spinner" aria-hidden="true" />
                          שומר נתונים...
                        </>
                      ) : isEditing ? (
                        'שמירת שינויים'
                      ) : (
                        'שמירת קטגוריה'
                      )}
                    </button>

                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={handleCancelForm}
                      disabled={isBusy}
                    >
                      ביטול
                    </button>
                  </div>
                </form>
              </section>
            )}
          </>
        )}
      </main>
    </div>
  );
}

export default VehicleCategoriesPage;
