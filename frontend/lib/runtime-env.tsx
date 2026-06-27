import "server-only";

/**
 * Injects runtime configuration into the page as `window.__ENV__`, before any client code runs.
 *
 * Rendered inside the force-dynamic `(app)` layout, so `process.env.API_BASE_URL` is read on
 * the server at *request* time. This lets the API base URL be set at deploy time without a
 * rebuild — unlike `NEXT_PUBLIC_*`, which Next.js bakes into the client bundle at build time.
 */
export function RuntimeEnv() {
  const env = { API_BASE_URL: process.env.API_BASE_URL || "http://localhost:8000" };
  return (
    <script
      dangerouslySetInnerHTML={{
        __html: `window.__ENV__=Object.assign(window.__ENV__||{},${JSON.stringify(env)});`,
      }}
    />
  );
}
