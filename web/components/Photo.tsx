import type { Dish } from "../lib/types";
import { photoView } from "../lib/photo";

type Props = {
  dish: Pick<Dish, "name" | "photo_url" | "photo_credit" | "photo_credit_url"> | null | undefined;
  className?: string;
  /** Height classes for the image box; defaults to a 4:3 box. */
  sizeClass?: string;
};

export function Photo({ dish, className = "", sizeClass = "aspect-[4/3]" }: Props) {
  const { src, credit, label } = photoView(dish);
  return (
    <figure className={`m-0 ${className}`}>
      {src ? (
        <img
          src={src}
          alt={dish?.name ?? ""}
          loading="lazy"
          className={`block ${sizeClass} w-full rounded-t-card object-cover`}
        />
      ) : (
        <div
          role="img"
          aria-label="No photo"
          className={`flex ${sizeClass} w-full flex-col items-center justify-center gap-1 rounded-t-card bg-steam text-muted`}
        >
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
            <circle cx="12" cy="12" r="9" />
            <circle cx="12" cy="12" r="5" />
          </svg>
          <span className="text-xs">No photo</span>
        </div>
      )}
      <figcaption className="px-1 pt-1 text-xs text-muted">
        {credit && (
          <>
            <a href={credit.href} target="_blank" rel="noopener noreferrer" className="underline">
              {credit.text}
            </a>
            {" · "}
          </>
        )}
        {label}
      </figcaption>
    </figure>
  );
}
