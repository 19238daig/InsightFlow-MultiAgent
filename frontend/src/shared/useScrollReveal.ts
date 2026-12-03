import { useEffect, useRef } from 'react';

/**
 * Progressive scroll reveal.
 *
 * Where the browser supports view timelines the CSS animation already runs, so
 * this hook stays inert (no observers, no class churn). Elsewhere it observes
 * the container's [data-reveal] items and marks them as they enter the
 * viewport. Elements above the fold are revealed on the next frame instead of
 * animating, so first paint never flashes.
 *
 * Re-runs whenever `deps` change because list pages swap content in place.
 */
export function useScrollReveal<T extends HTMLElement>(
  deps: readonly unknown[] = [],
  selector = '[data-reveal]',
) {
  const ref = useRef<T>(null);
  useEffect(() => {
    const root = ref.current;
    if (!root || typeof window === 'undefined') return;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
    if (reduced.matches) return;
    const timelines =
      typeof CSS !== 'undefined' && typeof CSS.supports === 'function'
        ? CSS.supports('animation-timeline: view()')
        : false;
    if (timelines) return;

    root.classList.add('js-reveal');
    const items = [...root.querySelectorAll<HTMLElement>(selector)].filter(
      (el) => !el.hasAttribute('data-revealed'),
    );
    items.forEach((el, index) => el.style.setProperty('--ds-reveal-index', String(index % 8)));
    if (!items.length) return;

    if (typeof IntersectionObserver === 'undefined') {
      items.forEach((el) => el.setAttribute('data-revealed', ''));
      return;
    }

    // Anything visible before the observer attaches is painted without motion.
    const frame = requestAnimationFrame(() => {
      const viewport = root.getBoundingClientRect();
      for (const el of items) {
        const box = el.getBoundingClientRect();
        if (box.top < viewport.bottom && box.bottom > viewport.top) {
          el.style.transitionDelay = '0ms';
          el.setAttribute('data-revealed', '');
        }
      }
    });

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          entry.target.setAttribute('data-revealed', '');
          observer.unobserve(entry.target);
        }
      },
      { root, rootMargin: '0px 0px -6% 0px', threshold: 0.04 },
    );
    items.forEach((el) => {
      if (!el.hasAttribute('data-revealed')) observer.observe(el);
    });

    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      items.forEach((el) => {
        el.style.removeProperty('--ds-reveal-index');
        el.style.removeProperty('transition-delay');
      });
      root.classList.remove('js-reveal');
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return ref;
}
