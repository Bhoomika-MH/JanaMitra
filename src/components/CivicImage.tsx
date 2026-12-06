import { useState } from 'react';

interface CivicImageProps {
  src: string;
  alt: string;
  className?: string;
  priority?: boolean;
  fallbackLabel?: string;
}

/**
 * Responsive image component with native lazy loading (unless above-the-fold priority)
 * and a clean architectural fallback if an asset is temporarily unavailable.
 */
export default function CivicImage({
  src,
  alt,
  className = 'w-full h-full object-cover',
  priority = false,
  fallbackLabel = 'Janamitra Civic Infrastructure',
}: CivicImageProps) {
  const [failed, setFailed] = useState(false);

  if (failed) {
    return (
      <div
        role="img"
        aria-label={alt}
        className={`flex items-center justify-center bg-[#0d131f] text-slate-300 jm-city-grid ${className}`}
      >
        <span className="text-xs font-tech tracking-widest uppercase px-4 text-center opacity-80">
          {fallbackLabel}
        </span>
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={alt}
      loading={priority ? 'eager' : 'lazy'}
      decoding="async"
      onError={() => setFailed(true)}
      className={className}
    />
  );
}
