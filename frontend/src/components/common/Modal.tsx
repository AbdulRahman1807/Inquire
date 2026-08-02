import React, { useEffect, useId, useRef } from 'react';
import { XIcon } from './Icons';

export interface ModalProps {
  isOpen: boolean;
  onClose: () => void;
  title?: string;
  description?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  size?: 'sm' | 'md' | 'lg' | 'xl';
}

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

export const Modal: React.FC<ModalProps> = ({
  isOpen,
  onClose,
  title,
  description,
  children,
  footer,
  size = 'md',
}) => {
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const previouslyFocusedRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
        return;
      }
      // Focus trap: keep Tab/Shift+Tab cycling within the dialog instead of
      // escaping to the page behind the backdrop.
      if (e.key === 'Tab' && dialogRef.current) {
        const focusable = dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR);
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    if (isOpen) {
      previouslyFocusedRef.current = document.activeElement as HTMLElement | null;
      document.body.style.overflow = 'hidden';
      window.addEventListener('keydown', handleKeyDown);

      const focusable = dialogRef.current?.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR);
      (focusable && focusable.length > 0 ? focusable[0] : dialogRef.current)?.focus();
    }

    return () => {
      document.body.style.overflow = 'unset';
      window.removeEventListener('keydown', handleKeyDown);
      if (isOpen) previouslyFocusedRef.current?.focus();
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const sizeClasses = {
    sm: 'max-w-md',
    md: 'max-w-lg',
    lg: 'max-w-2xl',
    xl: 'max-w-4xl',
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 sm:p-6 overflow-y-auto">
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm transition-opacity animate-fade-in"
        onClick={onClose}
      />

      {/* Modal Dialog */}
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={title ? titleId : undefined}
        aria-describedby={description ? `${titleId}-description` : undefined}
        tabIndex={-1}
        className={`relative w-full ${sizeClasses[size]} bg-white border border-slate-200 rounded-xl shadow-2xl overflow-hidden z-10 animate-scale-up focus:outline-none dark:bg-zinc-900 dark:border-zinc-800`}
      >
        {/* Header */}
        {(title || description) && (
          <div className="flex items-start justify-between p-5 border-b border-slate-200 dark:border-zinc-800">
            <div>
              {title && (
                <h3 id={titleId} className="text-lg font-semibold text-slate-900 dark:text-zinc-100">
                  {title}
                </h3>
              )}
              {description && (
                <p id={`${titleId}-description`} className="text-sm text-slate-500 mt-1 dark:text-zinc-400">
                  {description}
                </p>
              )}
            </div>
            <button
              onClick={onClose}
              aria-label="Close dialog"
              className="p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition dark:text-zinc-500 dark:hover:text-zinc-100 dark:hover:bg-zinc-800"
            >
              <XIcon size={20} />
            </button>
          </div>
        )}

        {/* Content */}
        <div className="p-5 text-slate-700 max-h-[75vh] overflow-y-auto dark:text-zinc-300">{children}</div>

        {/* Footer */}
        {footer && (
          <div className="px-5 py-4 bg-slate-50/80 border-t border-slate-200 flex items-center justify-end space-x-3 dark:bg-zinc-950/40 dark:border-zinc-800">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
};
