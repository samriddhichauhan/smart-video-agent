"use client";

import { ErrorState } from "@/components/states";

export default function AppError({ reset }: { error: Error; reset: () => void }) {
  return <ErrorState title="This page hit a problem" message="Reload it to continue. Your saved work isn't affected." onRetry={reset} />;
}
