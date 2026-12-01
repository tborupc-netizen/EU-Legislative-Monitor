"use client";
import { useLinkStatus } from "next/link";
import { LoaderCircle } from "lucide-react";

/** A fixed-size indicator inside a Link. Only its opacity changes, so nothing shifts. */
export function LinkPending({ className = "" }: { className?: string }) {
  const { pending } = useLinkStatus();
  return (
    <LoaderCircle
      aria-hidden
      data-pending={pending || undefined}
      className={
        "ml-auto size-3.5 shrink-0 text-muted-foreground transition-opacity " +
        (pending ? "animate-spin opacity-100" : "opacity-0") +
        " " +
        className
      }
    />
  );
}
