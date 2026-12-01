import { Skeleton } from "@/components/ui/skeleton";

/** Neutral placeholder while a page's server data loads. Layout and navigation stay in place. */
export function PageSkeleton({ rows = 6 }: { rows?: number }) {
  return (
    <div data-loading aria-busy="true" aria-live="polite" className="space-y-6">
      <span className="sr-only">Indlæser…</span>
      <Skeleton className="h-9 w-72 max-w-full" />
      <div className="grid grid-cols-1 divide-y rounded-lg border sm:grid-cols-3 sm:divide-x sm:divide-y-0">
        {[0, 1, 2].map((i) => (
          <div key={i} className="space-y-2 px-5 py-4">
            <Skeleton className="h-3 w-32" />
            <Skeleton className="h-6 w-16" />
          </div>
        ))}
      </div>
      <SectionSkeleton rows={rows} />
    </div>
  );
}

export function SectionSkeleton({ rows = 6 }: { rows?: number }) {
  return (
    <div data-loading aria-busy="true" className="panel">
      <div className="panel-head">
        <Skeleton className="h-5 w-48" />
      </div>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="lineitem">
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-4 w-20" />
        </div>
      ))}
    </div>
  );
}
