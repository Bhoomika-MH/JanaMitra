export function JanamitraIcon({
  size = 40,
  variant = 'auto',
}: {
  size?: number;
  variant?: 'auto' | 'light' | 'dark';
}) {
  const plateClass =
    variant === 'dark'
      ? 'fill-[#0B1324] stroke-[#1E3A5F]'
      : variant === 'light'
        ? 'fill-[#0F1C2E] stroke-[#1E3A5F]'
        : 'fill-[#0F1C2E] dark:fill-[#0B1324] stroke-[#1E3A5F]';

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 100 100"
      role="img"
      aria-label="Janamitra civic emblem"
      className="shrink-0 rounded-2xl shadow-sm"
    >
      <rect x="1.5" y="1.5" width="97" height="97" rx="23" className={plateClass} strokeWidth="2.5" />
      {/* Minimalist architectural skyline pillars */}
      <path
        d="M22 76 V54 M38 76 V42 M62 76 V42 M78 76 V54"
        stroke="#1E40AF"
        strokeWidth="6"
        strokeLinecap="round"
        opacity="0.7"
      />
      <path
        d="M22 76 V58 M38 76 V48 M62 76 V48 M78 76 V58"
        stroke="#0D9488"
        strokeWidth="3.5"
        strokeLinecap="round"
      />
      {/* Connecting bridge curve */}
      <path
        d="M18 56 C34 26, 66 26, 82 56"
        fill="none"
        stroke="#22D3EE"
        strokeWidth="4.5"
        strokeLinecap="round"
      />
      {/* Abstract citizen & community embrace */}
      <circle cx="50" cy="24" r="6.5" fill="#F6F4EF" />
      <path
        d="M36 45 C40 36, 60 36, 64 45"
        fill="none"
        stroke="#14B8A6"
        strokeWidth="4.5"
        strokeLinecap="round"
      />
      {/* Community connectivity nodes */}
      <circle cx="22" cy="54" r="4" fill="#22D3EE" />
      <circle cx="78" cy="54" r="4" fill="#22D3EE" />
      <line
        x1="16"
        y1="78"
        x2="84"
        y2="78"
        stroke="#F6F4EF"
        strokeWidth="3.5"
        strokeLinecap="round"
        opacity="0.9"
      />
    </svg>
  );
}

export default function JanamitraLogo({
  size = 40,
  showWordmark = true,
  subtitle = 'Your Voice. Our Responsibility.',
  variant = 'auto',
}: {
  size?: number;
  showWordmark?: boolean;
  subtitle?: string;
  variant?: 'auto' | 'light' | 'dark';
}) {
  const titleColor =
    variant === 'dark' ? 'text-[#F6F4EF]' : variant === 'light' ? 'text-[#0F1C2E]' : 'cs-text';
  const subColor =
    variant === 'dark' ? 'text-cyan-300/90' : variant === 'light' ? 'text-teal-700' : 'cs-text-subtle';

  return (
    <div className="inline-flex items-center gap-3 text-left select-none">
      <JanamitraIcon size={size} variant={variant} />

      {showWordmark && (
        <div className="leading-none">
          <div className="flex items-baseline gap-0.5">
            <span className={`font-wordmark font-bold text-lg sm:text-xl ${titleColor}`}>
              Janamitra
            </span>
            <span className="w-1.5 h-1.5 rounded-full bg-[#14b8a6] inline-block ml-0.5" aria-hidden="true" />
          </div>
          {subtitle && (
            <p className={`text-[10px] font-tech font-semibold tracking-[0.14em] uppercase mt-1 ${subColor}`}>
              {subtitle}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
