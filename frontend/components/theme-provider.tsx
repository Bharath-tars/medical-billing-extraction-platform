"use client";

import { ThemeProvider as NextThemesProvider } from "next-themes";

/** Client wrapper around next-themes so the server root layout can stay a server component. */
export function ThemeProvider({
  children,
  ...props
}: React.ComponentProps<typeof NextThemesProvider>) {
  return <NextThemesProvider {...props}>{children}</NextThemesProvider>;
}
