"use client";
import Link from "next/link";
import { useEffect, useRef, useState, type ComponentProps } from "react";

/** A pointer that only sweeps across the menu should not load every page it crosses. */
const HOVER_MS = 50;

/**
 * A link to a page of the app. Nothing is loaded while it is merely visible: with the default
 * prefetch, one view of "Mine sager" sent 30-60 requests that did not contain the pages' data.
 * On intent (the pointer rests on it, keyboard focus or touch) the whole page is loaded, so it is
 * usually ready when the click comes. A click without prior intent navigates as usual.
 */
export function NavLink({
  onMouseEnter,
  onMouseLeave,
  onFocus,
  onTouchStart,
  ...props
}: Omit<ComponentProps<typeof Link>, "prefetch">) {
  const [intent, setIntent] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  return (
    <Link
      {...props}
      prefetch={intent}
      onMouseEnter={(e) => {
        onMouseEnter?.(e);
        clearTimeout(timer.current);
        timer.current = setTimeout(() => setIntent(true), HOVER_MS);
      }}
      onMouseLeave={(e) => {
        onMouseLeave?.(e);
        clearTimeout(timer.current);
      }}
      onFocus={(e) => {
        onFocus?.(e);
        setIntent(true);
      }}
      onTouchStart={(e) => {
        onTouchStart?.(e);
        setIntent(true);
      }}
    />
  );
}
