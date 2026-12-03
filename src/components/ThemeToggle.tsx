import { Monitor, Moon, Sun } from 'lucide-react';
import { ThemeMode, useTheme } from '../lib/themeContext';

const OPTIONS: { id: ThemeMode; label: string; Icon: typeof Sun }[] = [
  { id: 'light', label: 'Light', Icon: Sun },
  { id: 'dark', label: 'Dark', Icon: Moon },
  { id: 'system', label: 'System', Icon: Monitor },
];

export default function ThemeToggle({ compact = false }: { compact?: boolean }) {
  const { mode, setMode } = useTheme();

  return (
    <div
      role="group"
      aria-label="Application theme mode"
      className="inline-flex items-center rounded-full p-1 border cs-border cs-surface-muted"
    >
      {OPTIONS.map(({ id, label, Icon }) => {
        const active = mode === id;
        return (
          <button
            key={id}
            type="button"
            onClick={() => setMode(id)}
            aria-pressed={active}
            title={`Switch to ${label} theme`}
            className={`inline-flex items-center gap-1 rounded-full text-xs font-bold transition focus-visible:outline-2 focus-visible:outline-[#2563EB] ${
              compact ? 'px-2.5 py-1.5' : 'px-3 py-1.5'
            } ${
              active
                ? 'bg-[#2563EB] text-white shadow-sm'
                : 'cs-text-muted hover:opacity-90'
            }`}
          >
            <Icon className="w-3.5 h-3.5" />
            {!compact && <span className="hidden sm:inline">{label}</span>}
          </button>
        );
      })}
    </div>
  );
}
