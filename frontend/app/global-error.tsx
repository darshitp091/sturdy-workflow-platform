"use client";

import { useEffect } from "react";
import * as Sentry from "@sentry/nextjs";

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    Sentry.captureException(error);
  }, [error]);

  return <html lang="en"><body><main className="global-error-page"><div><span aria-hidden="true">!</span><h1>We couldn’t load this page</h1><p>The problem has been recorded. Try again, and contact support if it continues.</p><button type="button" onClick={reset}>Try again</button></div></main></body></html>;
}