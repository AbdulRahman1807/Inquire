import React, { useState, useCallback } from 'react';
import type { Toast, ToastType } from '../../types';
import { ToastContext } from './ToastContext';
import { CheckIcon, AlertTriangleIcon, AlertCircleIcon, InfoIcon, XIcon } from './Icons';

export const ToastProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const removeToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const addToast = useCallback((title: string, message?: string, type: ToastType = 'info') => {
    const id = Math.random().toString(36).substring(2, 9);
    const newToast: Toast = { id, title, message, type };
    setToasts((prev) => [...prev, newToast]);

    setTimeout(() => {
      removeToast(id);
    }, 4000);
  }, [removeToast]);

  return (
    <ToastContext.Provider value={{ addToast, removeToast }}>
      {children}
      <div
        className="fixed bottom-5 right-5 z-50 flex flex-col space-y-2 max-w-sm pointer-events-none"
        aria-label="Notifications"
      >
        {toasts.map((toast) => (
          <div
            key={toast.id}
            role={toast.type === 'error' ? 'alert' : 'status'}
            aria-live={toast.type === 'error' ? 'assertive' : 'polite'}
            className={`pointer-events-auto flex items-start p-4 rounded-xl border shadow-xl backdrop-blur-md transition-all duration-300 animate-slide-up ${
              toast.type === 'success'
                ? 'bg-emerald-50/95 border-emerald-200 text-emerald-900 dark:bg-emerald-500/10 dark:border-emerald-500/20 dark:text-emerald-300'
                : toast.type === 'error'
                ? 'bg-rose-50/95 border-rose-200 text-rose-900 dark:bg-rose-500/10 dark:border-rose-500/20 dark:text-rose-300'
                : toast.type === 'warning'
                ? 'bg-amber-50/95 border-amber-200 text-amber-900 dark:bg-amber-500/10 dark:border-amber-500/20 dark:text-amber-300'
                : 'bg-white border-slate-200 text-slate-900 shadow-lg dark:bg-zinc-900 dark:border-zinc-800 dark:text-zinc-100'
            }`}
          >
            <div className="mr-3 mt-0.5">
              {toast.type === 'success' && <CheckIcon className="text-emerald-600 dark:text-emerald-400" size={18} />}
              {toast.type === 'error' && <AlertCircleIcon className="text-rose-600 dark:text-rose-400" size={18} />}
              {toast.type === 'warning' && (
                <AlertTriangleIcon className="text-amber-600 dark:text-amber-400" size={18} />
              )}
              {toast.type === 'info' && <InfoIcon className="text-cyan-600 dark:text-cyan-400" size={18} />}
            </div>
            <div className="flex-1">
              <h4 className="text-sm font-semibold">{toast.title}</h4>
              {toast.message && <p className="text-xs opacity-80 mt-1">{toast.message}</p>}
            </div>
            <button
              onClick={() => removeToast(toast.id)}
              aria-label="Dismiss notification"
              className="ml-2 text-slate-400 hover:text-slate-700 p-1 dark:text-zinc-500 dark:hover:text-zinc-200"
            >
              <XIcon size={14} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
};
