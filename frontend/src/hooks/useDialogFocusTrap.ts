/** Manages focus restoration and Escape / Tab focus trapping inside modal dialogs. */

import { type RefObject, useEffect, useRef } from "react";

interface UseDialogFocusTrapParams {
  isOpen: boolean;
  panelRef: RefObject<HTMLElement | null>;
  initialFocusRef: RefObject<HTMLElement | null>;
  returnFocusRef: RefObject<HTMLElement | null>;
  onClose: () => void;
}

/** Trap Tab navigation inside an open dialog and restore focus on Escape or close. */
export function useDialogFocusTrap({
  isOpen,
  panelRef,
  initialFocusRef,
  returnFocusRef,
  onClose,
}: UseDialogFocusTrapParams): void {
  const wasOpenRef = useRef<boolean>(false);

  useEffect(() => {
    if (isOpen) {
      wasOpenRef.current = true;
      window.setTimeout(() => {
        initialFocusRef.current?.focus();
      }, 0);
    } else if (wasOpenRef.current) {
      wasOpenRef.current = false;
      returnFocusRef.current?.focus();
    }
  }, [initialFocusRef, isOpen, returnFocusRef]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
        return;
      }
      if (e.key !== "Tab" || !panelRef.current) return;
      const focusable = Array.from(
        panelRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), input:not([disabled]), select:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
        )
      ).filter((el) => !el.closest('[hidden], [aria-hidden="true"]'));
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
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose, panelRef]);
}
