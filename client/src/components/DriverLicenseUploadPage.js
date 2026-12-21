import React, { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import AppHeader from './AppHeader';
import {
  getDriverLicenseSignedUrl,
  getDriverLicenseUpload,
  uploadDriverLicense,
} from '../services/driverLicenseUploadService';

const MAX_FILE_SIZE_BYTES = 5242880; // 5 MB
const ACCEPT_ATTRIBUTE = '.jpg,.jpeg,.png,.pdf,image/jpeg,image/png,application/pdf';
const ALLOWED_MIME_TYPES = new Set(['image/jpeg', 'image/png', 'application/pdf']);
const ALLOWED_EXTENSIONS = new Set(['jpg', 'jpeg', 'png', 'pdf']);
const MIME_ALIASES = {
  'image/jpg': 'image/jpeg',
  'image/pjpeg': 'image/jpeg',
};

const STATUS_META = {
  pending_review: {
    label: 'ממתין לבדיקה',
    className: 'license-status-badge--pending',
    description: 'הקובץ התקבל במערכת וממתין לבדיקה ואישור.',
  },
  approved: {
    label: 'מאושר',
    className: 'license-status-badge--approved',
    description: 'רישיון הנהיגה אושר ומוכן לשימוש בהשכרות.',
  },
  rejected: {
    label: 'נדחה',
    className: 'license-status-badge--rejected',
    description: 'הקובץ שהועלה נדחה. ניתן להעלות צילום או PDF ברור יותר להחלפה.',
  },
};

function getFileExtension(filename) {
  if (!filename || !filename.includes('.')) return '';
  return filename.split('.').pop().trim().toLowerCase();
}

function normalizeMimeType(rawType) {
  if (!rawType) return '';
  const cleaned = rawType.split(';')[0].trim().toLowerCase();
  return MIME_ALIASES[cleaned] || cleaned;
}

function isImageFile(file) {
  if (!file) return false;
  const normalized = normalizeMimeType(file.type);
  if (normalized === 'image/jpeg' || normalized === 'image/png') {
    return true;
  }
  const ext = getFileExtension(file.name);
  return ext === 'jpg' || ext === 'jpeg' || ext === 'png';
}

function formatFileSize(bytes) {
  if (typeof bytes !== 'number' || Number.isNaN(bytes) || bytes < 0) {
    return '—';
  }
  if (bytes < 1024) {
    return `${bytes} בייט`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatUploadDate(isoValue) {
  if (!isoValue) return '—';
  const date = new Date(isoValue);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat('he-IL', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date);
}

function formatContentTypeLabel(contentType) {
  switch (contentType) {
    case 'image/jpeg':
      return 'תמונת JPEG';
    case 'image/png':
      return 'תמונת PNG';
    case 'application/pdf':
      return 'מסמך PDF';
    default:
      return contentType || '—';
  }
}

function validateSelectedFile(file) {
  if (!file) {
    return 'נא לבחור קובץ להעלאה.';
  }
  if (file.size === 0) {
    return 'הקובץ שנבחר ריק (0 בייט). נא לבחור קובץ תקין.';
  }
  if (file.size > MAX_FILE_SIZE_BYTES) {
    return 'גודל הקובץ חורג מהמגבלה המותרת (עד 5 MB).';
  }

  const normalizedType = normalizeMimeType(file.type);
  const ext = getFileExtension(file.name);

  if (normalizedType) {
    if (!ALLOWED_MIME_TYPES.has(normalizedType)) {
      return 'סוג הקובץ אינו נתמך. ניתן להעלות קבצי JPEG, PNG או PDF בלבד.';
    }
    if (ext && !ALLOWED_EXTENSIONS.has(ext)) {
      return 'סיומת הקובץ אינה נתמכת. ניתן להעלות קבצי JPG, PNG או PDF בלבד.';
    }
    return null;
  }

  if (!ALLOWED_EXTENSIONS.has(ext)) {
    return 'סוג הקובץ אינו נתמך. ניתן להעלות קבצי JPEG, PNG או PDF בלבד.';
  }

  return null;
}

/**
 * מסך העלאה, החלפה וצפייה ברישיון נהיגה למשתמש מחובר.
 */
function DriverLicenseUploadPage({ userEmail, authToken, onLogout }) {
  const [uploadRecord, setUploadRecord] = useState(null);
  const [isInitialLoading, setIsInitialLoading] = useState(true);
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [fileError, setFileError] = useState('');
  const [isUploading, setIsUploading] = useState(false);
  const [isOpeningFile, setIsOpeningFile] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [feedback, setFeedback] = useState(null); // { type: 'success' | 'error' | 'info', text: string }
  const [isAuthExpired, setIsAuthExpired] = useState(false);
  const [fallbackSignedLink, setFallbackSignedLink] = useState(null);

  const fileInputRef = useRef(null);

  // טעינת מטא-דאטה וסטטוס קיימים בעת הכניסה למסך
  useEffect(() => {
    let isMounted = true;

    async function loadExistingUpload() {
      if (!authToken) {
        setIsInitialLoading(false);
        return;
      }

      setIsInitialLoading(true);
      try {
        const data = await getDriverLicenseUpload(authToken);
        if (isMounted) {
          setUploadRecord(data.has_upload ? data.upload : null);
          setIsAuthExpired(false);
        }
      } catch (err) {
        if (!isMounted) return;
        if (err.status === 401) {
          setIsAuthExpired(true);
        }
        setFeedback({
          type: 'error',
          text: err.message || 'אירעה שגיאה בטעינת פרטי רישיון הנהיגה.',
        });
      } finally {
        if (isMounted) {
          setIsInitialLoading(false);
        }
      }
    }

    loadExistingUpload();
    return () => {
      isMounted = false;
    };
  }, [authToken]);

  // יצירת תצוגה מקדימה לתמונה וניקוי URL.revokeObjectURL למניעת דליפות זיכרון
  useEffect(() => {
    if (!selectedFile || !isImageFile(selectedFile)) {
      setPreviewUrl(null);
      return undefined;
    }

    const objectUrl = URL.createObjectURL(selectedFile);
    setPreviewUrl(objectUrl);

    return () => {
      URL.revokeObjectURL(objectUrl);
    };
  }, [selectedFile]);

  const clearSelectedFile = () => {
    setSelectedFile(null);
    setFileError('');
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const applySelectedFile = (file) => {
    setFeedback(null);
    setFallbackSignedLink(null);

    if (!file) {
      clearSelectedFile();
      return;
    }

    const validationError = validateSelectedFile(file);
    if (validationError) {
      setSelectedFile(null);
      setFileError(validationError);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
      return;
    }

    setFileError('');
    setSelectedFile(file);
  };

  const handleFileInputChange = (event) => {
    const file = event.target.files && event.target.files[0];
    applySelectedFile(file || null);
  };

  const handleDragOver = (event) => {
    event.preventDefault();
    if (!isUploading) {
      setIsDragging(true);
    }
  };

  const handleDragLeave = (event) => {
    event.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (event) => {
    event.preventDefault();
    setIsDragging(false);
    if (isUploading) return;

    const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
    if (file) {
      applySelectedFile(file);
    }
  };

  const handleUploadSubmit = async (event) => {
    event.preventDefault();
    if (!selectedFile || isUploading) return;

    const validationError = validateSelectedFile(selectedFile);
    if (validationError) {
      setFileError(validationError);
      return;
    }

    setIsUploading(true);
    setFeedback(null);
    setFileError('');
    setFallbackSignedLink(null);

    try {
      const result = await uploadDriverLicense(authToken, selectedFile);

      if (result.upload) {
        setUploadRecord(result.upload);
      } else {
        const refreshed = await getDriverLicenseUpload(authToken);
        setUploadRecord(refreshed.has_upload ? refreshed.upload : null);
      }

      clearSelectedFile();
      setIsAuthExpired(false);
      setFeedback({
        type: 'success',
        text: result.replaced
          ? 'רישיון הנהיגה הוחלף בהצלחה והועבר למצב "ממתין לבדיקה".'
          : 'רישיון הנהיגה הועלה בהצלחה והועבר למצב "ממתין לבדיקה".',
      });
    } catch (err) {
      if (err.status === 401) {
        setIsAuthExpired(true);
      }
      setFeedback({
        type: 'error',
        text: err.message || 'העלאת רישיון הנהיגה נכשלה. נא לנסות שוב.',
      });
    } finally {
      setIsUploading(false);
    }
  };

  const handleViewLicense = async () => {
    if (!uploadRecord || isOpeningFile) return;

    setIsOpeningFile(true);
    setFeedback(null);
    setFallbackSignedLink(null);

    try {
      const result = await getDriverLicenseSignedUrl(authToken);
      setIsAuthExpired(false);

      const openedWindow = window.open(result.signed_url, '_blank', 'noopener,noreferrer');
      if (!openedWindow) {
        setFallbackSignedLink({
          url: result.signed_url,
          expiresIn: result.expires_in,
        });
      }
    } catch (err) {
      if (err.status === 401) {
        setIsAuthExpired(true);
      }
      setFeedback({
        type: 'error',
        text: err.message || 'לא ניתן היה לפתוח את קובץ רישיון הנהיגה.',
      });
    } finally {
      setIsOpeningFile(false);
    }
  };

  // הגנה משנית במקרה שהרכיב הוצג ללא טוקן תקף
  if (!authToken) {
    return (
      <div className="app-shell">
        <AppHeader userEmail={userEmail} onLogout={onLogout} />
        <main className="page-container page-container--narrow">
          <section className="surface-card">
            <h1 className="surface-card__title">נדרשת התחברות</h1>
            <p className="empty-state__desc" style={{ marginBottom: 16 }}>
              כדי להעלות רישיון נהיגה או לצפות בסטטוס האימות יש להתחבר לחשבון Car-HybRent.
            </p>
            <Link to="/" className="btn btn-primary">
              מעבר למסך ההתחברות
            </Link>
          </section>
        </main>
      </div>
    );
  }

  const statusInfo = uploadRecord
    ? STATUS_META[uploadRecord.status] || {
        label: uploadRecord.status,
        className: 'license-status-badge--pending',
        description: '',
      }
    : null;

  const isReplacing = Boolean(uploadRecord);

  return (
    <div className="app-shell">
      <AppHeader userEmail={userEmail} onLogout={onLogout} />

      <main className="page-container page-container--narrow">
        <div className="back-bar">
          <Link to="/" className="btn btn-ghost">
            <span aria-hidden="true">→</span>
            חזרה למרכז השירות
          </Link>
        </div>

        <section className="page-hero">
          <h1 className="page-hero__title">העלאת רישיון נהיגה</h1>
          <p className="page-hero__subtitle">
            העלו צילום ברור או קובץ PDF של רישיון הנהיגה שלכם לצורך אימות החשבון. הקובץ נשמר באחסון פרטי ומאובטח.
          </p>
        </section>

        {feedback && (
          <div
            role="alert"
            className={`alert ${
              feedback.type === 'success'
                ? 'alert--success'
                : feedback.type === 'info'
                ? 'alert--info'
                : 'alert--error'
            }`}
          >
            <div className="alert__body">
              <span>{feedback.text}</span>
              {isAuthExpired && (
                <div style={{ marginTop: 10 }}>
                  <button type="button" className="btn btn-secondary" onClick={onLogout}>
                    התחברות מחדש
                  </button>
                </div>
              )}
            </div>
          </div>
        )}

        {isInitialLoading ? (
          <section className="surface-card">
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span className="spinner" aria-hidden="true" />
              <span>טוען נתוני רישיון נהיגה...</span>
            </div>
          </section>
        ) : (
          <>
            {/* כרטיס מצב רישיון נוכחי */}
            <section className="surface-card" aria-labelledby="saved-license-heading">
              <div className="license-card-header">
                <h2 id="saved-license-heading" className="surface-card__title" style={{ margin: 0 }}>
                  סטטוס רישיון נהיגה שמור
                </h2>
                {statusInfo && (
                  <span className={`status-badge ${statusInfo.className}`}>
                    {statusInfo.label}
                  </span>
                )}
              </div>

              {uploadRecord ? (
                <div className="license-summary">
                  {statusInfo && statusInfo.description && (
                    <p className="license-summary__hint">{statusInfo.description}</p>
                  )}

                  <dl className="license-meta-grid">
                    <div className="license-meta-item">
                      <dt className="license-meta-item__label">שם קובץ</dt>
                      <dd className="license-meta-item__value license-meta-item__value--break">
                        {uploadRecord.original_filename}
                      </dd>
                    </div>
                    <div className="license-meta-item">
                      <dt className="license-meta-item__label">סוג קובץ</dt>
                      <dd className="license-meta-item__value">
                        {formatContentTypeLabel(uploadRecord.content_type)}
                      </dd>
                    </div>
                    <div className="license-meta-item">
                      <dt className="license-meta-item__label">גודל קובץ</dt>
                      <dd className="license-meta-item__value">
                        {formatFileSize(uploadRecord.file_size_bytes)}
                      </dd>
                    </div>
                    <div className="license-meta-item">
                      <dt className="license-meta-item__label">תאריך העלאה</dt>
                      <dd className="license-meta-item__value">
                        {formatUploadDate(uploadRecord.uploaded_at)}
                      </dd>
                    </div>
                  </dl>

                  <div className="license-summary__actions">
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={handleViewLicense}
                      disabled={isOpeningFile || isUploading}
                    >
                      {isOpeningFile ? (
                        <>
                          <span className="spinner" aria-hidden="true" />
                          <span>מייצר קישור מאובטח...</span>
                        </>
                      ) : (
                        <>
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
                            <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                            <circle cx="12" cy="12" r="3" />
                          </svg>
                          <span>צפייה ברישיון</span>
                        </>
                      )}
                    </button>
                    <span className="license-summary__ttl-note">
                      הקישור נפתח בלשונית חדשה ותקף לזמן קצר מטעמי אבטחה.
                    </span>
                  </div>

                  {fallbackSignedLink && (
                    <div className="alert alert--info" style={{ marginTop: 14, marginBottom: 0 }}>
                      <div>
                        הדפדפן חסם פתיחה אוטומטית של לשונית חדשה.{' '}
                        <a
                          href={fallbackSignedLink.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="license-inline-link"
                        >
                          לחץ כאן לפתיחת הרישיון
                        </a>{' '}
                        (תקף למשך {fallbackSignedLink.expiresIn} שניות).
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <div className="empty-state" style={{ marginBottom: 0, marginTop: 14 }}>
                  <p className="empty-state__title">עדיין לא הועלה רישיון נהיגה</p>
                  <p className="empty-state__desc">
                    בחרו קובץ תמונה (JPG / PNG) או PDF בטופס שלמטה כדי להעלות את רישיון הנהיגה שלכם.
                  </p>
                </div>
              )}
            </section>

            {/* טופס העלאה / החלפת קובץ */}
            <section className="surface-card" aria-labelledby="upload-form-heading">
              <h2 id="upload-form-heading" className="surface-card__title">
                {isReplacing ? 'החלפת קובץ רישיון נהיגה' : 'העלאת קובץ רישיון נהיגה'}
              </h2>
              <p className="license-form-note">
                {isReplacing
                  ? 'העלאת קובץ חדש תחליף את הקובץ הקיים ותאפס את הסטטוס ל-"ממתין לבדיקה".'
                  : 'קבצים מותרים: JPEG, PNG או PDF בלבד. גודל קובץ מרבי: 5 MB.'}
              </p>

              <form onSubmit={handleUploadSubmit} className="license-upload-form">
                <div
                  className={`upload-dropzone${isDragging ? ' upload-dropzone--active' : ''}${
                    isUploading ? ' upload-dropzone--disabled' : ''
                  }`}
                  onDragOver={handleDragOver}
                  onDragLeave={handleDragLeave}
                  onDrop={handleDrop}
                >
                  <input
                    ref={fileInputRef}
                    id="driver-license-file"
                    type="file"
                    accept={ACCEPT_ATTRIBUTE}
                    onChange={handleFileInputChange}
                    disabled={isUploading}
                    className="upload-dropzone__input"
                  />

                  <div className="upload-dropzone__icon" aria-hidden="true">
                    <svg
                      width="28"
                      height="28"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    >
                      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                      <polyline points="17 8 12 3 7 8" />
                      <line x1="12" y1="3" x2="12" y2="15" />
                    </svg>
                  </div>

                  <p className="upload-dropzone__title">גררו קובץ לכאן או בחרו מהמחשב</p>
                  <p className="upload-dropzone__hint">JPEG, PNG או PDF • עד 5 MB</p>

                  <label
                    htmlFor="driver-license-file"
                    className={`btn btn-secondary${isUploading ? ' btn--disabled-link' : ''}`}
                  >
                    בחירת קובץ
                  </label>
                </div>

                {fileError && (
                  <p role="alert" className="form-field__error" style={{ margin: 0 }}>
                    {fileError}
                  </p>
                )}

                {selectedFile && (
                  <div className="upload-preview">
                    <div className="upload-preview__header">
                      <span className="upload-preview__title">תצוגה מקדימה לפני העלאה</span>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={clearSelectedFile}
                        disabled={isUploading}
                      >
                        הסר קובץ
                      </button>
                    </div>

                    {previewUrl ? (
                      <div className="upload-preview__image-wrap">
                        <img
                          src={previewUrl}
                          alt="תצוגה מקדימה של רישיון הנהיגה שנבחר"
                          className="upload-preview__img"
                        />
                        <div className="upload-preview__caption">
                          <span className="upload-preview__filename">{selectedFile.name}</span>
                          <span className="upload-preview__size">{formatFileSize(selectedFile.size)}</span>
                        </div>
                      </div>
                    ) : (
                      <div className="upload-preview__pdf">
                        <span className="upload-preview__pdf-badge" aria-hidden="true">
                          PDF
                        </span>
                        <div className="upload-preview__pdf-meta">
                          <span className="upload-preview__filename">{selectedFile.name}</span>
                          <span className="upload-preview__size">{formatFileSize(selectedFile.size)}</span>
                        </div>
                      </div>
                    )}
                  </div>
                )}

                <div className="form-actions">
                  <button
                    type="submit"
                    className="btn btn-primary"
                    disabled={!selectedFile || isUploading}
                  >
                    {isUploading ? (
                      <>
                        <span className="spinner" aria-hidden="true" />
                        <span>מעלה קובץ...</span>
                      </>
                    ) : isReplacing ? (
                      'החלפת רישיון נהיגה'
                    ) : (
                      'העלאת רישיון נהיגה'
                    )}
                  </button>

                  {selectedFile && !isUploading && (
                    <button type="button" className="btn btn-secondary" onClick={clearSelectedFile}>
                      ביטול בחירה
                    </button>
                  )}
                </div>
              </form>
            </section>
          </>
        )}
      </main>
    </div>
  );
}

export default DriverLicenseUploadPage;
