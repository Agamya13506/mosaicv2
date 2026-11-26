'use client';

import { useEffect } from 'react';

export default function WaterFeedback() {
  useEffect(() => {
    function ripple(event: MouseEvent) {
      if (!(event.target instanceof Element) || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
      const button = event.target.closest<HTMLButtonElement>('button.button, button.template');
      if (!button || button.disabled) return;

      const bounds = button.getBoundingClientRect();
      const x = event.detail ? event.clientX - bounds.left : bounds.width / 2;
      const y = event.detail ? event.clientY - bounds.top : bounds.height / 2;
      const radius = Math.hypot(Math.max(x, bounds.width - x), Math.max(y, bounds.height - y));
      button.querySelector('.water-press')?.remove();
      const crest = document.createElement('span');
      crest.className = 'water-press';
      crest.setAttribute('aria-hidden', 'true');
      Object.assign(crest.style, {
        width: radius * 2 + 'px', height: radius * 2 + 'px',
        left: x - radius + 'px', top: y - radius + 'px'
      });
      button.appendChild(crest);
      const motion = crest.animate([
        { transform: 'scale(0.04)', opacity: 0.24 },
        { transform: 'scale(1)', opacity: 0 }
      ], { duration: 680, easing: 'cubic-bezier(.16,.72,.28,1)' });
      motion.onfinish = () => crest.remove();
    }
    document.addEventListener('click', ripple, true);
    return () => document.removeEventListener('click', ripple, true);
  }, []);
  return null;
}
