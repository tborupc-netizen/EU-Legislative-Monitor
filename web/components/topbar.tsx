"use client";
import { useSyncExternalStore } from "react";
import { createPortal } from "react-dom";

/** The slot at the right end of the top bar (components/shell.tsx). */
export const TOPBAR_END = "topbar-end";

const noop = () => () => {};

/** Renders its children in the top bar's right end, e.g. "Opdateret …" on a case. */
export function TopbarEnd({ children }: { children: React.ReactNode }) {
  // The slot exists only in the browser; on the server nothing is rendered here.
  const slot = useSyncExternalStore(
    noop,
    () => document.getElementById(TOPBAR_END),
    () => null,
  );
  return slot ? createPortal(children, slot) : null;
}
