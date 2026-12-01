import { PageSkeleton } from "@/components/page-skeleton";

// Shown instantly on navigation. Next.js prefetches this boundary for dynamic routes, so the
// sidebar stays and the skeleton appears without waiting for the server.
export default function Loading() {
  return <PageSkeleton />;
}
