"use client";
import { Button } from "@/components/ui/button";
export default function ErrorView({ reset }: { reset: () => void }) {
  return (
    <div className="panel p-5" role="alert">
      <h2>Visningen kunne ikke hentes</h2>
      <p className="my-3">Forbindelsen til datakilden mislykkedes.</p>
      <Button onClick={reset}>Prøv igen</Button>
    </div>
  );
}
