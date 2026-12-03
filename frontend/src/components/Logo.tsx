export function LogoMark({ className = "size-6" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
      <rect width="24" height="24" rx="6" className="fill-primary" />
      <rect x="7.5" y="5" width="9" height="14" rx="2" fill="none" stroke="white" strokeWidth="1.8" />
      <path d="M10.8 9.6 14 12l-3.2 2.4z" fill="white" />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="flex items-center gap-2">
      <LogoMark />
      <span className="text-sm font-semibold">Kairos</span>
    </span>
  );
}
