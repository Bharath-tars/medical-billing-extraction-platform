"use client";

import { useEffect } from "react";

/**
 * Top-level fallback for errors thrown in the root layout itself. It replaces the entire
 * document, so it must render its own <html>/<body>.
 */
export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <html lang="en">
      <body
        style={{
          margin: 0,
          minHeight: "100vh",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: "1rem",
          padding: "1.5rem",
          textAlign: "center",
          fontFamily:
            "ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif",
          background: "#fff",
          color: "#0a0a0a",
        }}
      >
        <h1 style={{ fontSize: "1.5rem", fontWeight: 600, margin: 0 }}>
          Application error
        </h1>
        <p style={{ maxWidth: "28rem", color: "#666", margin: 0, fontSize: "0.875rem" }}>
          A critical error occurred. Reloading the page may resolve it.
        </p>
        <button
          onClick={reset}
          style={{
            border: 0,
            borderRadius: "0.5rem",
            padding: "0.5rem 1rem",
            fontSize: "0.875rem",
            fontWeight: 500,
            cursor: "pointer",
            background: "#0a0a0a",
            color: "#fafafa",
          }}
        >
          Reload
        </button>
      </body>
    </html>
  );
}
