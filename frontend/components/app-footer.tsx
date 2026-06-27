import { Heart } from "lucide-react";

/** Static site-wide footer. */
export function AppFooter() {
  return (
    <footer className="border-t py-4 text-center text-sm text-muted-foreground">
      <p className="inline-flex items-center justify-center gap-1.5">
        Made with
        <Heart className="size-3.5 fill-rose-500 text-rose-500" aria-hidden />
        by Bharath
      </p>
    </footer>
  );
}
