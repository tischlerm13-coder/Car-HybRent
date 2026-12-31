import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import AppHeader from './AppHeader';
import ReservationRequestModal, { getIsraelNowParts } from './ReservationRequestModal';
import { buildIsraelDateTimeString } from '../services/reservationService';
import { getVehicleCategories } from '../services/vehicleCategoryService';
import {
  getVehicleManufacturers,
  searchVehiclesByDateTime,
  searchVehiclesByManufacturer,
} from '../services/vehicleService';
import '../styles/vehicles.css';
import '../styles/vehicleSearch.css';

const SEARCH_MODES = {
  DATETIME: 'datetime',
  MANUFACTURER: 'manufacturer',
};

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

function formatVehicleCount(count) {
  return count === 1 ? 'רכב אחד' : `${count} רכבים`;
}

function formatDateDisplay(dateStr) {
  if (!dateStr) return '';
  const parts = dateStr.split('-');
  if (parts.length !== 3) return dateStr;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

function validateDateTimeSearch(values, israelNow = getIsraelNowParts()) {
  const errors = {};

  if (!values.startDate) {
    errors.startDate = 'נא לבחור תאריך תחילת שכירות';
  }

  if (!values.startTime) {
    errors.startTime = 'נא לבחור שעת תחילת שכירות';
  }

  if (!values.endDate) {
    errors.endDate = 'נא לבחור תאריך סיום שכירות';
  }

  if (!values.endTime) {
    errors.endTime = 'נא לבחור שעת סיום שכירות';
  }

  const hasStart = Boolean(values.startDate && values.startTime);
  const hasEnd = Boolean(values.endDate && values.endTime);

  if (hasStart) {
    const startKey = `${values.startDate}T${values.startTime}`;
    if (startKey < israelNow.dateTimeKey) {
      errors.startDate = 'מועד תחילת השכירות אינו יכול להיות בעבר (לפי שעון ישראל)';
    }

    if (hasEnd) {
      const endKey = `${values.endDate}T${values.endTime}`;
      if (endKey <= startKey) {
        errors.endDate = 'מועד סיום השכירות חייב להיות מאוחר ממועד תחילת השכירות';
      }
    }
  }

  return errors;
}

/**
 * מסך חיפוש רכב מאוחד: חיפוש לפי זמן שכירות (ברירת מחדל) וחיפוש לפי יצרן.
 */
function VehicleSearchPage({ userEmail, authToken, onLogout }) {
  const israelToday = getIsraelNowParts().dateStr;

  const [searchMode, setSearchMode] = useState(SEARCH_MODES.DATETIME);
  const [categories, setCategories] = useState([]);

  // מצב חיפוש לפי זמן שכירות (ברירת מחדל)
  const [startDate, setStartDate] = useState('');
  const [startTime, setStartTime] = useState('');
  const [endDate, setEndDate] = useState('');
  const [endTime, setEndTime] = useState('');
  const [dateTimeErrors, setDateTimeErrors] = useState({});
  const [lastSearchedRange, setLastSearchedRange] = useState(null);

  // מצב חיפוש לפי יצרן
  const [manufacturers, setManufacturers] = useState([]);
  const [hasLoadedManufacturers, setHasLoadedManufacturers] = useState(false);
  const [isLoadingManufacturers, setIsLoadingManufacturers] = useState(false);
  const [manufacturersError, setManufacturersError] = useState('');
  const [query, setQuery] = useState('');
  const [isDropdownOpen, setIsDropdownOpen] = useState(false);
  const [manufacturerInputError, setManufacturerInputError] = useState('');
  const [lastSearchedQuery, setLastSearchedQuery] = useState('');

  // מצב תוצאות חיפוש משותף לשתי השיטות
  const [results, setResults] = useState([]);
  const [isSearching, setIsSearching] = useState(false);
  const [searchError, setSearchError] = useState('');
  const [hasSearched, setHasSearched] = useState(false);
  const [selectedVehicleForReservation, setSelectedVehicleForReservation] = useState(null);

  const comboboxRef = useRef(null);

  const categoryNameById = useMemo(() => {
    const map = new Map();
    for (const category of categories) {
      map.set(category.id, category.name);
    }
    return map;
  }, [categories]);

  const filteredManufacturers = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    if (!normalized) {
      return manufacturers;
    }
    return manufacturers.filter((item) =>
      String(item.manufacturer || '')
        .toLowerCase()
        .includes(normalized)
    );
  }, [manufacturers, query]);

  const loadCategories = useCallback(async () => {
    try {
      const categoriesList = await getVehicleCategories(authToken);
      setCategories(categoriesList);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
      }
    }
  }, [authToken, onLogout]);

  const loadManufacturers = useCallback(async () => {
    if (hasLoadedManufacturers || isLoadingManufacturers) {
      return;
    }

    setIsLoadingManufacturers(true);
    setManufacturersError('');

    try {
      const manufacturersList = await getVehicleManufacturers(authToken);
      setManufacturers(manufacturersList);
      setHasLoadedManufacturers(true);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setManufacturersError(err.message || 'אירעה שגיאה בטעינת רשימת היצרנים');
    } finally {
      setIsLoadingManufacturers(false);
    }
  }, [authToken, hasLoadedManufacturers, isLoadingManufacturers, onLogout]);

  useEffect(() => {
    loadCategories();
  }, [loadCategories]);

  useEffect(() => {
    if (searchMode === SEARCH_MODES.MANUFACTURER && !hasLoadedManufacturers) {
      loadManufacturers();
    }
  }, [searchMode, hasLoadedManufacturers, loadManufacturers]);

  useEffect(() => {
    if (!isDropdownOpen) return undefined;

    const handleClickOutside = (event) => {
      if (comboboxRef.current && !comboboxRef.current.contains(event.target)) {
        setIsDropdownOpen(false);
      }
    };
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setIsDropdownOpen(false);
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isDropdownOpen]);

  const handleModeChange = (nextMode) => {
    if (nextMode === searchMode || isSearching) return;

    setSearchMode(nextMode);
    setResults([]);
    setHasSearched(false);
    setSearchError('');
    setDateTimeErrors({});
    setManufacturerInputError('');
    setManufacturersError('');
    setIsDropdownOpen(false);
    setSelectedVehicleForReservation(null);
    setLastSearchedQuery('');
    setLastSearchedRange(null);
  };

  const clearDateTimeFieldError = (fieldName) => {
    setDateTimeErrors((prev) => {
      if (!prev[fieldName]) return prev;
      const next = { ...prev };
      delete next[fieldName];
      return next;
    });
  };

  const handleDateTimeSubmit = async (event) => {
    event.preventDefault();
    if (isSearching) return;

    const values = { startDate, startTime, endDate, endTime };
    const validationErrors = validateDateTimeSearch(values);

    if (Object.keys(validationErrors).length > 0) {
      setDateTimeErrors(validationErrors);
      setSearchError('');
      return;
    }

    setDateTimeErrors({});
    setSearchError('');
    setIsSearching(true);

    try {
      const startIso = buildIsraelDateTimeString(startDate, startTime);
      const endIso = buildIsraelDateTimeString(endDate, endTime);
      const vehicles = await searchVehiclesByDateTime(authToken, startIso, endIso);
      setResults(vehicles);
      setLastSearchedRange({ startDate, startTime, endDate, endTime });
      setHasSearched(true);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setSearchError(err.message || 'אירעה שגיאה בעת חיפוש הרכבים');
      setHasSearched(false);
    } finally {
      setIsSearching(false);
    }
  };

  const handleClearDateTime = () => {
    if (isSearching) return;
    setStartDate('');
    setStartTime('');
    setEndDate('');
    setEndTime('');
    setDateTimeErrors({});
    setSearchError('');
    setResults([]);
    setHasSearched(false);
    setLastSearchedRange(null);
    setSelectedVehicleForReservation(null);
  };

  const runManufacturerSearch = async (rawTerm) => {
    if (isSearching) return;

    const trimmed = String(rawTerm ?? '').trim();
    if (!trimmed) {
      setManufacturerInputError('נא להזין או לבחור שם יצרן לחיפוש');
      setSearchError('');
      return;
    }

    setManufacturerInputError('');
    setSearchError('');
    setIsDropdownOpen(false);
    setIsSearching(true);

    try {
      const vehicles = await searchVehiclesByManufacturer(authToken, trimmed);
      setResults(vehicles);
      setLastSearchedQuery(trimmed);
      setHasSearched(true);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setSearchError(err.message || 'אירעה שגיאה בעת חיפוש הרכבים');
      setHasSearched(false);
    } finally {
      setIsSearching(false);
    }
  };

  const handleManufacturerSubmit = (event) => {
    event.preventDefault();
    runManufacturerSearch(query);
  };

  const handleSelectManufacturer = (manufacturerName) => {
    setQuery(manufacturerName);
    setManufacturerInputError('');
    setIsDropdownOpen(false);
    runManufacturerSearch(manufacturerName);
  };

  const handleClearManufacturer = () => {
    if (isSearching) return;
    setQuery('');
    setManufacturerInputError('');
    setSearchError('');
    setResults([]);
    setHasSearched(false);
    setLastSearchedQuery('');
    setIsDropdownOpen(false);
    setSelectedVehicleForReservation(null);
  };

  const hasDateTimeValue = Boolean(startDate || startTime || endDate || endTime || hasSearched);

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
          <h1 className="page-hero__title">חיפוש רכב</h1>
          <p className="page-hero__subtitle">
            חפש רכבים זמינים לפי תאריך ושעת שכירות או לפי יצרן הרכב.
          </p>
        </section>

        {searchMode === SEARCH_MODES.MANUFACTURER && manufacturersError && (
          <div className="alert alert--error" role="alert">
            <span>{manufacturersError}</span>
          </div>
        )}

        <section className="surface-card" aria-label="אפשרויות חיפוש רכב">
          <div className="vehicle-search-tabs" role="tablist" aria-label="שיטת חיפוש רכב">
            <button
              type="button"
              role="tab"
              id="tab-datetime-search"
              aria-selected={searchMode === SEARCH_MODES.DATETIME}
              aria-controls="panel-datetime-search"
              className={`vehicle-search-tab ${
                searchMode === SEARCH_MODES.DATETIME ? 'vehicle-search-tab--active' : ''
              }`}
              onClick={() => handleModeChange(SEARCH_MODES.DATETIME)}
              disabled={isSearching}
            >
              חיפוש לפי זמן שכירות
            </button>

            <button
              type="button"
              role="tab"
              id="tab-manufacturer-search"
              aria-selected={searchMode === SEARCH_MODES.MANUFACTURER}
              aria-controls="panel-manufacturer-search"
              className={`vehicle-search-tab ${
                searchMode === SEARCH_MODES.MANUFACTURER ? 'vehicle-search-tab--active' : ''
              }`}
              onClick={() => handleModeChange(SEARCH_MODES.MANUFACTURER)}
              disabled={isSearching}
            >
              חיפוש לפי יצרן
            </button>
          </div>

          {searchMode === SEARCH_MODES.DATETIME ? (
            <div
              id="panel-datetime-search"
              role="tabpanel"
              aria-labelledby="tab-datetime-search"
            >
              <h2 className="surface-card__title">חיפוש לפי זמן שכירות</h2>

              <form className="vehicle-search-form" onSubmit={handleDateTimeSubmit} noValidate>
                <div className="vehicle-datetime-grid">
                  <div className="reservation-form-section">
                    <h3 className="reservation-form-section__title">תחילת השכירות</h3>
                    <div className="reservation-form-grid">
                      <div className="form-field">
                        <label className="form-field__label" htmlFor="searchStartDate">
                          תאריך התחלה
                        </label>
                        <input
                          id="searchStartDate"
                          type="date"
                          min={israelToday}
                          className={`form-field__input ${
                            dateTimeErrors.startDate ? 'vehicles-input--error' : ''
                          }`}
                          value={startDate}
                          onChange={(e) => {
                            const nextStartDate = e.target.value;
                            setStartDate(nextStartDate);
                            clearDateTimeFieldError('startDate');
                            if (!endDate || endDate < nextStartDate) {
                              setEndDate(nextStartDate);
                              clearDateTimeFieldError('endDate');
                            }
                          }}
                          disabled={isSearching}
                        />
                        {dateTimeErrors.startDate && (
                          <span className="form-field__error" role="alert">
                            {dateTimeErrors.startDate}
                          </span>
                        )}
                      </div>

                      <div className="form-field">
                        <label className="form-field__label" htmlFor="searchStartTime">
                          שעת התחלה
                        </label>
                        <input
                          id="searchStartTime"
                          type="time"
                          className={`form-field__input ${
                            dateTimeErrors.startTime ? 'vehicles-input--error' : ''
                          }`}
                          value={startTime}
                          onChange={(e) => {
                            setStartTime(e.target.value);
                            clearDateTimeFieldError('startTime');
                          }}
                          disabled={isSearching}
                        />
                        {dateTimeErrors.startTime && (
                          <span className="form-field__error" role="alert">
                            {dateTimeErrors.startTime}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="reservation-form-section">
                    <h3 className="reservation-form-section__title">סיום השכירות</h3>
                    <div className="reservation-form-grid">
                      <div className="form-field">
                        <label className="form-field__label" htmlFor="searchEndDate">
                          תאריך סיום
                        </label>
                        <input
                          id="searchEndDate"
                          type="date"
                          min={startDate || israelToday}
                          className={`form-field__input ${
                            dateTimeErrors.endDate ? 'vehicles-input--error' : ''
                          }`}
                          value={endDate}
                          onChange={(e) => {
                            setEndDate(e.target.value);
                            clearDateTimeFieldError('endDate');
                          }}
                          disabled={isSearching}
                        />
                        {dateTimeErrors.endDate && (
                          <span className="form-field__error" role="alert">
                            {dateTimeErrors.endDate}
                          </span>
                        )}
                      </div>

                      <div className="form-field">
                        <label className="form-field__label" htmlFor="searchEndTime">
                          שעת סיום
                        </label>
                        <input
                          id="searchEndTime"
                          type="time"
                          className={`form-field__input ${
                            dateTimeErrors.endTime ? 'vehicles-input--error' : ''
                          }`}
                          value={endTime}
                          onChange={(e) => {
                            setEndTime(e.target.value);
                            clearDateTimeFieldError('endTime');
                          }}
                          disabled={isSearching}
                        />
                        {dateTimeErrors.endTime && (
                          <span className="form-field__error" role="alert">
                            {dateTimeErrors.endTime}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                </div>

                <div className="vehicle-search-actions vehicle-search-actions--datetime">
                  <button type="submit" className="btn btn-primary" disabled={isSearching}>
                    {isSearching ? (
                      <>
                        <span className="spinner" aria-hidden="true" />
                        מחפש רכבים...
                      </>
                    ) : (
                      'חפש רכבים'
                    )}
                  </button>

                  {hasDateTimeValue && (
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={handleClearDateTime}
                      disabled={isSearching}
                    >
                      נקה
                    </button>
                  )}
                </div>
              </form>
            </div>
          ) : (
            <div
              id="panel-manufacturer-search"
              role="tabpanel"
              aria-labelledby="tab-manufacturer-search"
            >
              <h2 className="surface-card__title">חיפוש לפי יצרן</h2>

              <form className="vehicle-search-form" onSubmit={handleManufacturerSubmit} noValidate>
                <div className="vehicle-search-controls">
                  <div className="manufacturer-combobox" ref={comboboxRef}>
                    <label
                      className="form-field__label"
                      htmlFor="manufacturerSearchInput"
                      style={{ display: 'block', marginBottom: 6 }}
                    >
                      שם יצרן
                    </label>

                    <div className="manufacturer-combobox__input-wrap">
                      <input
                        id="manufacturerSearchInput"
                        type="text"
                        role="combobox"
                        aria-expanded={isDropdownOpen}
                        aria-controls="manufacturerSuggestionsList"
                        aria-autocomplete="list"
                        className={`form-field__input manufacturer-combobox__input ${
                          manufacturerInputError ? 'vehicles-input--error' : ''
                        }`}
                        placeholder={
                          isLoadingManufacturers
                            ? 'טוען יצרנים...'
                            : 'בחר יצרן מהרשימה או הקלד שם יצרן (לדוגמה: Toyota, tes)'
                        }
                        value={query}
                        onFocus={() => setIsDropdownOpen(true)}
                        onChange={(e) => {
                          setQuery(e.target.value);
                          if (manufacturerInputError) setManufacturerInputError('');
                          setIsDropdownOpen(true);
                        }}
                        disabled={isSearching}
                        autoComplete="off"
                      />

                      <button
                        type="button"
                        className="manufacturer-combobox__toggle"
                        onClick={() => setIsDropdownOpen((prev) => !prev)}
                        aria-label={isDropdownOpen ? 'סגור רשימת יצרנים' : 'פתח רשימת יצרנים'}
                        disabled={isSearching}
                      >
                        <svg
                          width="18"
                          height="18"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          aria-hidden="true"
                        >
                          <polyline points={isDropdownOpen ? '18 15 12 9 6 15' : '6 9 12 15 18 9'} />
                        </svg>
                      </button>
                    </div>

                    {isDropdownOpen && (
                      <ul
                        id="manufacturerSuggestionsList"
                        role="listbox"
                        className="manufacturer-dropdown"
                      >
                        {isLoadingManufacturers ? (
                          <li className="manufacturer-dropdown__empty">טוען רשימת יצרנים...</li>
                        ) : filteredManufacturers.length > 0 ? (
                          filteredManufacturers.map((item) => (
                            <li
                              key={item.manufacturer}
                              role="option"
                              aria-selected={
                                query.trim().toLowerCase() === item.manufacturer.toLowerCase()
                              }
                            >
                              <button
                                type="button"
                                className="manufacturer-dropdown__option"
                                onClick={() => handleSelectManufacturer(item.manufacturer)}
                              >
                                <span className="manufacturer-dropdown__name">{item.manufacturer}</span>
                                <span className="manufacturer-dropdown__count">
                                  {formatVehicleCount(item.vehicle_count)}
                                </span>
                              </button>
                            </li>
                          ))
                        ) : manufacturers.length === 0 ? (
                          <li className="manufacturer-dropdown__empty">
                            אין יצרנים רשומים במערכת עדיין — ניתן עדיין להקליד ולחפש.
                          </li>
                        ) : (
                          <li className="manufacturer-dropdown__empty">
                            לא נמצא יצרן תואם ברשימה — ניתן ללחוץ על &quot;חפש רכבים&quot; לחיפוש חופשי.
                          </li>
                        )}
                      </ul>
                    )}
                  </div>

                  <div className="vehicle-search-actions" style={{ paddingTop: 26 }}>
                    <button type="submit" className="btn btn-primary" disabled={isSearching}>
                      {isSearching ? (
                        <>
                          <span className="spinner" aria-hidden="true" />
                          מחפש רכבים...
                        </>
                      ) : (
                        'חפש רכבים'
                      )}
                    </button>

                    {(query || hasSearched) && (
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={handleClearManufacturer}
                        disabled={isSearching}
                      >
                        נקה
                      </button>
                    )}
                  </div>
                </div>

                {manufacturerInputError && (
                  <span className="form-field__error" role="alert">
                    {manufacturerInputError}
                  </span>
                )}
              </form>
            </div>
          )}
        </section>

        {searchError && (
          <div className="alert alert--error" role="alert">
            <span>{searchError}</span>
          </div>
        )}

        <section className="surface-card" aria-label="תוצאות חיפוש רכבים" aria-live="polite">
          <div className="vehicles-toolbar">
            <h2 className="surface-card__title vehicles-toolbar__title">תוצאות החיפוש</h2>
            {hasSearched && !isSearching && (
              <span className="vehicles-count">
                {searchMode === SEARCH_MODES.DATETIME && lastSearchedRange
                  ? `${formatVehicleCount(results.length)} (${formatDateDisplay(
                      lastSearchedRange.startDate
                    )} ${lastSearchedRange.startTime} – ${formatDateDisplay(
                      lastSearchedRange.endDate
                    )} ${lastSearchedRange.endTime})`
                  : `${formatVehicleCount(results.length)} עבור "${lastSearchedQuery}"`}
              </span>
            )}
          </div>

          {isSearching ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '12px 0' }}>
              <span className="spinner" aria-hidden="true" />
              <span>מחפש רכבים במערכת...</span>
            </div>
          ) : !hasSearched ? (
            <div className="empty-state" style={{ marginBottom: 0 }}>
              <p className="empty-state__title">טרם בוצע חיפוש</p>
              <p className="empty-state__desc">
                {searchMode === SEARCH_MODES.DATETIME
                  ? 'בחר תאריך ושעה לתחילת השכירות ולסיומה, ולחץ על "חפש רכבים".'
                  : 'בחר יצרן מתוך הרשימה או הקלד שם יצרן ולחץ על "חפש רכבים".'}
              </p>
            </div>
          ) : results.length === 0 ? (
            <div className="empty-state" style={{ marginBottom: 0 }}>
              <p className="empty-state__title">
                {searchMode === SEARCH_MODES.DATETIME
                  ? 'לא נמצאו רכבים זמינים לתקופה שנבחרה'
                  : 'לא נמצאו רכבים מתאימים'}
              </p>
              <p className="empty-state__desc">
                {searchMode === SEARCH_MODES.DATETIME
                  ? 'אין כרגע רכבים פנויים להשכרה בטווח התאריכים והשעות שביקשת. ניתן לשנות מועדים או לעבור לחיפוש לפי יצרן.'
                  : `לא נמצאו רכבים הרשומים תחת היצרן "${lastSearchedQuery}". נסה יצרן אחר או חלק משם היצרן.`}
              </p>
            </div>
          ) : (
            <div className="vehicle-search-results-grid">
              {results.map((vehicle) => {
                const statusInfo = STATUS_META[vehicle.status] || {
                  label: vehicle.status || 'לא ידוע',
                  className: 'vehicles-status--inactive',
                };
                const categoryName = categoryNameById.get(vehicle.category_id) || 'לא צוינה';
                const propulsionLabel =
                  PROPULSION_LABELS[vehicle.propulsion_type] || vehicle.propulsion_type || '—';
                const rentalModelLabel =
                  RENTAL_MODEL_LABELS[vehicle.rental_model] || vehicle.rental_model || '—';

                return (
                  <article key={vehicle.id} className="vehicle-result-card">
                    <div className="vehicle-result-card__header">
                      <div>
                        <h3 className="vehicle-result-card__title">
                          {vehicle.make} {vehicle.model}
                        </h3>
                        <p className="vehicle-result-card__subtitle">שנת ייצור {vehicle.year}</p>
                      </div>
                      <span className={`vehicles-status-badge ${statusInfo.className}`}>
                        {statusInfo.label}
                      </span>
                    </div>

                    <dl className="vehicle-result-card__meta">
                      <div className="vehicle-result-card__meta-item">
                        <dt>יצרן</dt>
                        <dd>{vehicle.make}</dd>
                      </div>
                      <div className="vehicle-result-card__meta-item">
                        <dt>דגם</dt>
                        <dd>{vehicle.model}</dd>
                      </div>
                      <div className="vehicle-result-card__meta-item">
                        <dt>שנת ייצור</dt>
                        <dd className="vehicles-year">{vehicle.year}</dd>
                      </div>
                      <div className="vehicle-result-card__meta-item">
                        <dt>קטגוריה</dt>
                        <dd>{categoryName}</dd>
                      </div>
                      <div className="vehicle-result-card__meta-item">
                        <dt>סוג הנעה</dt>
                        <dd>{propulsionLabel}</dd>
                      </div>
                      <div className="vehicle-result-card__meta-item">
                        <dt>מודל השכרה</dt>
                        <dd>{rentalModelLabel}</dd>
                      </div>
                    </dl>

                    <div className="vehicle-result-card__footer">
                      <button
                        type="button"
                        className="btn btn-primary vehicle-result-card__reserve-btn"
                        onClick={() => setSelectedVehicleForReservation(vehicle)}
                      >
                        שריון רכב
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </main>

      {selectedVehicleForReservation && (
        <ReservationRequestModal
          vehicle={selectedVehicleForReservation}
          categoryName={categoryNameById.get(selectedVehicleForReservation.category_id)}
          authToken={authToken}
          onLogout={onLogout}
          onClose={() => setSelectedVehicleForReservation(null)}
        />
      )}
    </div>
  );
}

export default VehicleSearchPage;
