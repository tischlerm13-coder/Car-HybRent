import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import AppHeader from './AppHeader';
import PaymentMethodCard from './PaymentMethodCard';
import PaymentMethodForm from './PaymentMethodForm';
import {
  getPaymentMethods,
  createPaymentMethod,
  updatePaymentMethod,
  deletePaymentMethod,
} from '../services/paymentService';

/**
 * מסך "אמצעי התשלום שלי" המחובר ל-FastAPI ול-Supabase.
 */
function PaymentMethodPage({ userEmail, authToken, onLogout }) {
  const [paymentMethods, setPaymentMethods] = useState([]);
  const [isInitialLoading, setIsInitialLoading] = useState(true);
  const [isFormOpen, setIsFormOpen] = useState(false);
  const [editingMethod, setEditingMethod] = useState(null);
  const [isBusy, setIsBusy] = useState(false);
  const [feedback, setFeedback] = useState(null); // { type: 'success' | 'error', text: string }

  const loadPaymentMethods = useCallback(async () => {
    const methods = await getPaymentMethods(authToken);
    setPaymentMethods(methods);
  }, [authToken]);

  useEffect(() => {
    let isMounted = true;

    async function init() {
      setIsInitialLoading(true);
      try {
        const methods = await getPaymentMethods(authToken);
        if (isMounted) {
          setPaymentMethods(methods);
        }
      } catch (err) {
        if (!isMounted) return;
        if (err.status === 401) {
          onLogout();
          return;
        }
        setFeedback({ type: 'error', text: err.message || 'אירעה שגיאה בטעינת אמצעי התשלום' });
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

  const handleOpenCreate = () => {
    setFeedback(null);
    setEditingMethod(null);
    setIsFormOpen(true);
  };

  const handleOpenEdit = (method) => {
    setFeedback(null);
    setEditingMethod(method);
    setIsFormOpen(true);
  };

  const handleCancelForm = () => {
    if (isBusy) return;
    setIsFormOpen(false);
    setEditingMethod(null);
  };

  const handleApiError = (err, fallbackMessage) => {
    if (err.status === 401) {
      onLogout();
      return;
    }
    setFeedback({
      type: 'error',
      text: err.message || fallbackMessage,
    });
  };

  const handleFormSubmit = async (formValues) => {
    setIsBusy(true);
    setFeedback(null);

    try {
      const result = editingMethod
        ? await updatePaymentMethod(authToken, editingMethod.id, formValues)
        : await createPaymentMethod(authToken, formValues);

      // טעינה מחדש של הנתונים מ-Supabase לאחר פעולת השמירה
      await loadPaymentMethods();
      setIsFormOpen(false);
      setEditingMethod(null);
      setFeedback({
        type: 'success',
        text: result.message || 'אמצעי התשלום נשמר בהצלחה',
      });
    } catch (err) {
      handleApiError(err, 'שמירת אמצעי התשלום נכשלה');
    } finally {
      setIsBusy(false);
    }
  };

  const handleSetDefault = async (paymentMethodId) => {
    setIsBusy(true);
    setFeedback(null);

    try {
      await updatePaymentMethod(authToken, paymentMethodId, { is_default: true });
      await loadPaymentMethods();
      setFeedback({
        type: 'success',
        text: 'אמצעי התשלום הוגדר כברירת מחדל',
      });
    } catch (err) {
      handleApiError(err, 'לא ניתן לעדכן את אמצעי התשלום המועדף');
    } finally {
      setIsBusy(false);
    }
  };

  const handleDelete = async (paymentMethodId) => {
    setIsBusy(true);
    setFeedback(null);

    try {
      const result = await deletePaymentMethod(authToken, paymentMethodId);
      await loadPaymentMethods();
      if (editingMethod && editingMethod.id === paymentMethodId) {
        setIsFormOpen(false);
        setEditingMethod(null);
      }
      setFeedback({
        type: 'success',
        text: result.message || 'אמצעי התשלום נמחק בהצלחה',
      });
    } catch (err) {
      handleApiError(err, 'מחיקת אמצעי התשלום נכשלה');
    } finally {
      setIsBusy(false);
    }
  };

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
          <h1 className="page-hero__title">אמצעי התשלום שלי</h1>
          <p className="page-hero__subtitle">
            כאן ניתן לצפות באמצעי התשלום השמורים בחשבונך, להוסיף אמצעי חדש, לעדכן פרטים או למחוק.
          </p>
        </section>

        {feedback && (
          <div
            role="alert"
            className={`alert ${feedback.type === 'success' ? 'alert--success' : 'alert--error'}`}
          >
            <span>{feedback.text}</span>
          </div>
        )}

        {isInitialLoading ? (
          <section className="surface-card">
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span className="spinner" aria-hidden="true" />
              <span>טוען נתוני אמצעי תשלום...</span>
            </div>
          </section>
        ) : (
          <>
            <PaymentMethodCard
              paymentMethods={paymentMethods}
              isFormOpen={isFormOpen}
              isBusy={isBusy}
              onOpenCreate={handleOpenCreate}
              onOpenEdit={handleOpenEdit}
              onSetDefault={handleSetDefault}
              onDelete={handleDelete}
            />

            {isFormOpen && (
              <PaymentMethodForm
                initialMethod={editingMethod}
                isSubmitting={isBusy}
                onSubmit={handleFormSubmit}
                onCancel={handleCancelForm}
              />
            )}
          </>
        )}
      </main>
    </div>
  );
}

export default PaymentMethodPage;
