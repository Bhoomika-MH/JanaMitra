import { ReactNode, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { ChevronDown } from 'lucide-react';

export function RevealSection({
  children,
  className = '',
  delay = 0,
  id,
}: {
  children: ReactNode;
  className?: string;
  delay?: number;
  id?: string;
}) {
  return (
    <motion.div
      id={id}
      initial={{ opacity: 0, y: 22 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.16 }}
      transition={{ duration: 0.52, delay, ease: [0.22, 1, 0.36, 1] }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

export function StaggerContainer({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <motion.div
      initial="hidden"
      whileInView="show"
      viewport={{ once: true, amount: 0.12 }}
      variants={{
        hidden: {},
        show: { transition: { staggerChildren: 0.075 } },
      }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

export function StaggerItem({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <motion.div
      variants={{
        hidden: { opacity: 0, y: 18 },
        show: {
          opacity: 1,
          y: 0,
          transition: { duration: 0.45, ease: [0.22, 1, 0.36, 1] },
        },
      }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

export interface AccordionEntry {
  id: string;
  eyebrow: string;
  title: string;
  summary: string;
  details: string[];
}

export function AnimatedAccordion({ items }: { items: AccordionEntry[] }) {
  const [openId, setOpenId] = useState<string | null>(items[0]?.id || null);

  return (
    <div className="divide-y cs-border border cs-border rounded-3xl cs-card overflow-hidden">
      {items.map((item) => {
        const isOpen = openId === item.id;
        return (
          <div key={item.id}>
            <button
              type="button"
              aria-expanded={isOpen}
              onClick={() => setOpenId(isOpen ? null : item.id)}
              className="w-full px-5 sm:px-6 py-4 flex items-center justify-between gap-4 text-left cs-hover transition"
            >
              <div>
                <p className="text-[10px] font-tech font-bold tracking-widest uppercase cs-accent">
                  {item.eyebrow}
                </p>
                <p className="font-display font-bold text-base cs-text mt-0.5">{item.title}</p>
              </div>
              <motion.span
                animate={{ rotate: isOpen ? 180 : 0 }}
                transition={{ duration: 0.22 }}
                className="shrink-0 cs-text-muted"
              >
                <ChevronDown className="w-5 h-5" />
              </motion.span>
            </button>
            <AnimatePresence initial={false}>
              {isOpen && (
                <motion.div
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: 'auto', opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={{ duration: 0.26, ease: [0.22, 1, 0.36, 1] }}
                  className="overflow-hidden"
                >
                  <div className="px-5 sm:px-6 pb-5 pt-1 space-y-2.5 text-sm cs-text-muted">
                    <p className="leading-relaxed">{item.summary}</p>
                    <ul className="grid sm:grid-cols-2 gap-2 pt-1">
                      {item.details.map((d, i) => (
                        <li
                          key={i}
                          className="text-xs cs-surface-muted border cs-border rounded-xl px-3 py-2 flex items-center gap-2"
                        >
                          <span className="w-1.5 h-1.5 rounded-full bg-[#14b8a6] shrink-0" />
                          <span>{d}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        );
      })}
    </div>
  );
}

export function SkeletonCard({ lines = 3 }: { lines?: number }) {
  return (
    <div className="cs-card border rounded-2xl p-5 space-y-3 animate-pulse" aria-hidden="true">
      <div className="h-3 w-24 rounded-full cs-surface-muted" />
      <div className="h-5 w-3/4 rounded-lg cs-surface-muted" />
      {Array.from({ length: lines }).map((_, idx) => (
        <div key={idx} className="h-3 w-full rounded-full cs-surface-muted" />
      ))}
    </div>
  );
}
