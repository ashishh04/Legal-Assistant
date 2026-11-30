import clsx from "clsx";
import { useId } from "react";
import badgeUrl from "../assets/brand/ferrero-rocher-badge.png";
import wordmarkUrl from "../assets/brand/ferrero-rocher-wordmark.svg";

/* The brand's own marks, as on ferrerorocher.com (trademarks of the Ferrero Group; see src/assets/CREDITS.md):
   the round badge for light surfaces and the gold wordmark for chocolate ones. To change the logo, replace the two
   files in src/assets/brand. */

/** The round Ferrero Rocher badge (gold ring, white face): for light surfaces. */
export function BrandBadge({ height = 64, className }: { height?: number; className?: string }) {
  return <img src={badgeUrl} alt="Ferrero Rocher" width={Math.round(height * 219 / 174)} height={height}
    className={clsx("shrink-0 select-none", className)} draggable={false} />;
}

/** The gold Ferrero Rocher wordmark: for chocolate (dark) surfaces. */
export function BrandWordmark({ height = 40, className }: { height?: number; className?: string }) {
  return <img src={wordmarkUrl} alt="Ferrero Rocher" width={Math.round(height * 117 / 50)} height={height}
    className={clsx("shrink-0 select-none", className)} draggable={false} />;
}

/** The product's name under or beside the brand's mark. */
function ProductName({ onDark, size }: { onDark: boolean; size: "sm" | "md" | "lg" }) {
  return (
    <span className={clsx("block whitespace-nowrap font-semibold uppercase leading-none tracking-[0.3em]",
      size === "lg" ? "text-[10px]" : "text-[8.5px]", onDark ? "text-brand-accent" : "text-accent-ink")}>
      Case Intelligence
    </span>
  );
}

/** The brand with the product's name. `onDark` (navigation, brand panels): the gold wordmark with the name beneath;
 *  on light surfaces: the badge with the name beside it. */
export function Brand({ onDark = false, size = "md", className }: { onDark?: boolean; size?: "sm" | "md" | "lg"; className?: string }) {
  if (onDark) {
    const h = size === "lg" ? 46 : size === "sm" ? 30 : 36;
    return (
      <span className={clsx("inline-flex flex-col items-start gap-2", className)}>
        <BrandWordmark height={h} />
        <ProductName onDark size={size} />
      </span>
    );
  }
  const h = size === "lg" ? 64 : size === "sm" ? 40 : 50;
  return (
    <span className={clsx("inline-flex items-center gap-3", className)}>
      <BrandBadge height={h} />
      <ProductName onDark={false} size={size} />
    </span>
  );
}

/** The assistant's mark: a chocolate serif "F" on an ivory seal in a gold-foil ring (original artwork, so the
 *  assistant is never mistaken for the brand's own logo). */
export function Monogram({ size = 36, className }: { size?: number; className?: string }) {
  // One set of gradient ids per logo: when ids repeat, browsers use the first, which may sit in a hidden element (no fill).
  const id = useId().replace(/[^a-zA-Z0-9]/g, "");
  const ring = `ferrero-ring-${id}`;
  const face = `ferrero-face-${id}`;
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={clsx("shrink-0", className)} aria-hidden>
      <defs>
        <linearGradient id={ring} x1="0.12" y1="0" x2="0.88" y2="1">
          <stop offset="0" stopColor="#f9e5b0" />
          <stop offset="0.34" stopColor="#d5ac5b" />
          <stop offset="0.6" stopColor="#f3d592" />
          <stop offset="1" stopColor="#a87a33" />
        </linearGradient>
        <radialGradient id={face} cx="0.5" cy="0.36" r="0.68">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="1" stopColor="#f5ecdb" />
        </radialGradient>
      </defs>
      <circle cx="32" cy="32" r="32" fill={`url(#${ring})`} />
      <circle cx="32" cy="32" r="28.4" fill={`url(#${face})`} />
      <circle cx="32" cy="32" r="26.2" fill="none" stroke="#d5ac5b" strokeWidth="0.75" />
      <path fill="#5c3327"
        d="M20 18H44V26.5H42.6L41.2 20.8H31.5V30.6H38.2L39.4 27.4H40.6V36.4H39.4L38.2 33.2H31.5V43.6H36V46H21V43.6H25.5V20.8H20Z" />
    </svg>
  );
}
