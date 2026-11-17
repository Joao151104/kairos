import { useId } from "react";

/** Marca do Kairos: um quadro vertical (9:16) com play e uma faísca — "o momento certo". */
export function LogoMark({ className = "size-8" }: { className?: string }) {
  const gradientId = useId();
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true">
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#FFE14D" />
          <stop offset="1" stopColor="#FF9F1C" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill={`url(#${gradientId})`} />
      <rect x="8.5" y="6.5" width="12" height="19" rx="3" fill="none" stroke="#17130A" strokeWidth="2.4" />
      <path d="M12.8 12.4 18 16l-5.2 3.6z" fill="#17130A" />
      <path
        d="M23.5 3.6c.5 3 1.6 4.1 4.6 4.6-3 .5-4.1 1.6-4.6 4.6-.5-3-1.6-4.1-4.6-4.6 3-.5 4.1-1.6 4.6-4.6z"
        fill="#17130A"
        stroke="#FFC93A"
        strokeWidth="1.6"
        paintOrder="stroke"
      />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="flex items-center gap-2.5">
      <LogoMark />
      <span className="text-lg font-semibold tracking-tight text-white">
        kairos<span className="text-brand">.</span>
      </span>
    </span>
  );
}
