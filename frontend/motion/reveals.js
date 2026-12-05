import { seregaEmotional } from './serega-emotional.js';
import { seregaGentle } from './serega-gentle.js';

const observer = new IntersectionObserver(entries => {
  for (const entry of entries) {
    if (!entry.isIntersecting) continue;
    observer.unobserve(entry.target);
    if (entry.target.hasAttribute('data-emotional')) seregaEmotional(entry.target);
    else seregaGentle(entry.target);
  }
});

document.querySelectorAll('[data-emotional], [data-gentle]').forEach(element => observer.observe(element));
