export default function JanamitraLogo({
  size = 40,
  showWordmark = true,
  subtitle = 'YOUR VOICE. OUR RESPONSIBILITY.',
}: {
  size?: number;
  showWordmark?: boolean;
  subtitle?: string;
}) {
  return (
    <div className="inline-flex items-center gap-2.5 text-left">
      <svg
        width={size}
        height={size}
        viewBox="0 0 100 100"
        role="img"
        aria-label="Janamitra emblem"
        className="shrink-0 rounded-2xl shadow-md"
      >
        <defs>
          <linearGradient id="jm-logo-bg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#1E40AF" />
            <stop offset="55%" stopColor="#2563EB" />
            <stop offset="100%" stopColor="#06B6D4" />
          </linearGradient>
          <linearGradient id="jm-logo-bridge" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#34D399" />
            <stop offset="100%" stopColor="#FBBF24" />
          </linearGradient>
        </defs>
        <rect width="100" height="100" rx="24" fill="url(#jm-logo-bg)" />
        <path
          d="M18 76 V54 H28 V42 H40 V76 Z M43 76 V34 H57 V76 Z M60 76 V48 H72 V58 H82 V76 Z"
          fill="#FFFFFF"
          fillOpacity="0.24"
        />
        <path
          d="M22 44 C36 22, 64 22, 78 44"
          fill="none"
          stroke="url(#jm-logo-bridge)"
          strokeWidth="5"
          strokeLinecap="round"
        />
        <circle cx="50" cy="27" r="7.5" fill="#FFFFFF" />
        <circle cx="24" cy="45" r="5" fill="#34D399" stroke="#FFFFFF" strokeWidth="2" />
        <circle cx="76" cy="45" r="5" fill="#FBBF24" stroke="#FFFFFF" strokeWidth="2" />
        <rect x="16" y="75" width="68" height="5" rx="2.5" fill="#FFFFFF" fillOpacity="0.92" />
      </svg>

      {showWordmark && (
        <div>
          <p className="font-black leading-none tracking-tight cs-text text-base">
            Janamitra
          </p>
          {subtitle && (
            <p className="text-[10px] cs-text-subtle font-semibold tracking-widest uppercase mt-0.5">
              {subtitle}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
