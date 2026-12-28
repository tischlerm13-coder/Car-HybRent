import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import AppHeader from './AppHeader';
import { getVehicleCategories } from '../services/vehicleCategoryService';
import {
  getVehicleManufacturers,
  searchVehiclesByManufacturer,
} from '../services/vehicleService';
import '../styles/vehicles.css';
import '../styles/vehicleSearch.css';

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

/**
 * מסך חיפוש רכב לפי יצרן (בחירה מרשימת היצרנים הקיימים או הקלדה חופשית).
 */
function VehicleSearchPage({ userEmail, authToken, onLogout }) {
  const [manufacturers, setManufacturers] = useState([]);
  const [categories, setCategories] = useState([]);
  const [isLoadingManufacturers, setIsLoadingManufacturers] = useState(true);
  const [manufacturersError, setManufacturersError] = useState('');

  const [query, setQuery] = useState('');
  const [isDropdownOpen, setIsDropdownOpen] = useState(false);
  const [inputError, setInputError] = useState('');

  const [results, setResults] = useState([]);
  const [isSearching, setIsSearching] = useState(false);
  const [searchError, setSearchError] = useState('');
  const [hasSearched, setHasSearched] = useState(false);
  const [lastSearchedQuery, setLastSearchedQuery] = useState('');
  const [reservationNoticeVehicle, setReservationNoticeVehicle] = useState(null);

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

  const loadInitialData = useCallback(async () => {
    setIsLoadingManufacturers(true);
    setManufacturersError('');

    try {
      const [manufacturersList, categoriesList] = await Promise.all([
        getVehicleManufacturers(authToken),
        getVehicleCategories(authToken).catch((catErr) => {
          if (catErr.status === 401) throw catErr;
          return [];
        }),
      ]);
      setManufacturers(manufacturersList);
      setCategories(categoriesList);
    } catch (err) {
      if (err.status === 401) {
        onLogout();
        return;
      }
      setManufacturersError(err.message || 'אירעה שגיאה בטעינת רשימת היצרנים');
    } finally {
      setIsLoadingManufacturers(false);
    }
  }, [authToken, onLogout]);

  useEffect(() => {
    loadInitialData();
  }, [loadInitialData]);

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

  useEffect(() => {
    if (!reservationNoticeVehicle) return undefined;

    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setReservationNoticeVehicle(null);
      }
    };

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [reservationNoticeVehicle]);

  const runSearch = async (rawTerm) => {
    if (isSearching) return;

    const trimmed = String(rawTerm ?? '').trim();
    if (!trimmed) {
      setInputError('נא להזין או לבחור שם יצרן לחיפוש');
      setSearchError('');
      return;
    }

    setInputError('');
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

  const handleFormSubmit = (event) => {
    event.preventDefault();
    runSearch(query);
  };

  const handleSelectManufacturer = (manufacturerName) => {
    setQuery(manufacturerName);
    setInputError('');
    setIsDropdownOpen(false);
    runSearch(manufacturerName);
  };

  const handleClear = () => {
    if (isSearching) return;
    setQuery('');
    setInputError('');
    setSearchError('');
    setResults([]);
    setHasSearched(false);
    setLastSearchedQuery('');
    setIsDropdownOpen(false);
    setReservationNoticeVehicle(null);
  };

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
            חפש רכבים במערכת לפי שם היצרן — ניתן לבחור יצרן מהרשימה או להקליד שם יצרן בחיפוש חופשי.
          </p>
        </section>

        {manufacturersError && (
          <div className="alert alert--error" role="alert">
            <span>{manufacturersError}</span>
          </div>
        )}

        <section className="surface-card" aria-label="טופס חיפוש רכב לפי יצרן">
          <h2 className="surface-card__title">חיפוש לפי יצרן</h2>

          <form className="vehicle-search-form" onSubmit={handleFormSubmit} noValidate>
            <div className="vehicle-search-controls">
              <div className="manufacturer-combobox" ref={comboboxRef}>
                <label className="form-field__label" htmlFor="manufacturerSearchInput" style={{ display: 'block', marginBottom: 6 }}>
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
                      inputError ? 'vehicles-input--error' : ''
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
                      if (inputError) setInputError('');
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
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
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
                        <li key={item.manufacturer} role="option" aria-selected={query.trim().toLowerCase() === item.manufacturer.toLowerCase()}>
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
                    onClick={handleClear}
                    disabled={isSearching}
                  >
                    נקה
                  </button>
                )}
              </div>
            </div>

            {inputError && (
              <span className="form-field__error" role="alert">
                {inputError}
              </span>
            )}
          </form>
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
                {formatVehicleCount(results.length)} עבור &quot;{lastSearchedQuery}&quot;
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
                בחר יצרן מתוך הרשימה או הקלד שם יצרן ולחץ על &quot;חפש רכבים&quot;.
              </p>
            </div>
          ) : results.length === 0 ? (
            <div className="empty-state" style={{ marginBottom: 0 }}>
              <p className="empty-state__title">לא נמצאו רכבים מתאימים</p>
              <p className="empty-state__desc">
                לא נמצאו רכבים הרשומים תחת היצרן &quot;{lastSearchedQuery}&quot;. נסה יצרן אחר או חלק משם היצרן.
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
                        onClick={() => setReservationNoticeVehicle(vehicle)}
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

      {reservationNoticeVehicle && (
        <div
          className="reservation-modal-backdrop"
          role="presentation"
          onClick={() => setReservationNoticeVehicle(null)}
        >
          <div
            className="reservation-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="reservationModalTitle"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="reservation-modal__header">
              <h2 id="reservationModalTitle" className="reservation-modal__title">
                שריון רכב — {reservationNoticeVehicle.make} {reservationNoticeVehicle.model}
              </h2>
              <button
                type="button"
                className="btn btn-ghost reservation-modal__close"
                onClick={() => setReservationNoticeVehicle(null)}
                aria-label="סגור הודעה"
              >
                ✕
              </button>
            </div>

            <div className="alert alert--info" style={{ marginBottom: 18 }}>
              <span>
                אפשרות השריון נמצאת כרגע בפיתוח. בקרוב תוכלו לשריין את הרכב ולהמשיך בתהליך ההשכרה.
              </span>
            </div>

            <div className="reservation-modal__actions">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => setReservationNoticeVehicle(null)}
              >
                הבנתי
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default VehicleSearchPage;
