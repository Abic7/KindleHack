import '@fontsource/orbitron/latin-500.css';
import '@fontsource/orbitron/latin-700.css';
import '@fontsource/orbitron/latin-900.css';
import './style.css';
import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { marked } from 'marked';
import DOMPurify from 'dompurify';
import content from './content.json';
import dims from './img-dims.json';
import { diagramSvg } from './diagram.js';

gsap.registerPlugin(ScrollTrigger);

const REPO = 'https://github.com/Abic7/KindleHack';
const PORTFOLIO = 'https://cogniflow.com.au/portfolio';
marked.setOptions({ gfm: true, breaks: false });

// External links open safely; everything is sanitised before insertion.
DOMPurify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'A' && node.getAttribute('href') && /^https?:/i.test(node.getAttribute('href'))) {
    node.setAttribute('target', '_blank');
    node.setAttribute('rel', 'noopener noreferrer');
  }
});
const md = (s) => DOMPurify.sanitize(marked.parse(String(s ?? '')), {
  USE_PROFILES: { html: true },
  FORBID_TAGS: ['style', 'form', 'input', 'button', 'iframe', 'img'],
  FORBID_ATTR: ['style'],
});
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
// Only allow same-origin relative asset paths or https URLs for urls from content.
const safeUrl = (u, fallback) => (/^https:\/\//i.test(u) ? u : fallback);
const safePath = (p) => (/^[\w./-]+$/.test(p) && !p.includes('..') ? '/' + p.replace(/^\/+/, '') : '');
const pad = (i) => String(i + 1).padStart(2, '0');

const c = content;
document.title = c.meta.title;
document.querySelector('meta[name="description"]')?.setAttribute('content', c.meta.description);
['og:title', 'twitter:title'].forEach((k) => document.querySelector(`meta[property="${k}"],meta[name="${k}"]`)?.setAttribute('content', c.meta.title));
['og:description', 'twitter:description'].forEach((k) => document.querySelector(`meta[property="${k}"],meta[name="${k}"]`)?.setAttribute('content', c.meta.description));

let imgIndex = 0;
const allImages = [];
function figure(im) {
  const d = dims[im.src] || [800, 600];
  const ratio = d[0] / d[1];
  const cls = ratio < 0.9 ? 'portrait' : ratio > 3 ? 'wide' : 'landscape';
  const i = imgIndex++;
  allImages.push({ src: safePath(im.src), alt: im.alt, caption: im.caption });
  return `<figure class="shot ${cls}">
    <button class="zoom" type="button" data-i="${i}" aria-label="Enlarge image: ${esc(im.alt)}" aria-haspopup="dialog">
      <img src="${safePath(im.src)}" alt="${esc(im.alt)}" width="${d[0]}" height="${d[1]}" loading="lazy" decoding="async" />
    </button>
    ${im.caption ? `<figcaption>${esc(im.caption)}</figcaption>` : ''}
  </figure>`;
}

const LABEL = { tip: 'Tip', warning: 'Warning', note: 'Note' };
function step(s, i) {
  const co = s.callout;
  const ctype = co && LABEL[co.type] ? co.type : 'note';
  return `<article class="step" id="${esc(s.id)}" aria-labelledby="${esc(s.id)}-h">
    <header class="step-head">
      <span class="step-num" aria-hidden="true">${pad(i)}</span>
      <div><p class="kicker">${esc(s.kicker)}</p><h2 id="${esc(s.id)}-h">${esc(s.title)}</h2></div>
    </header>
    <div class="prose">${md(s.body_md)}</div>
    ${s.images?.length ? `<div class="gallery">${s.images.map(figure).join('')}</div>` : ''}
    ${co ? `<div class="callout callout-${ctype}" role="note"><span class="callout-label">${LABEL[ctype]}</span><div class="prose">${md(co.md)}</div></div>` : ''}
  </article>`;
}

function aiCol(who, cls, items) {
  return `<div class="vs-col ${cls}"><h3>${who === 'Me' ? 'Me' : 'Claude'}</h3><ul>${items.filter((x) => x.who === who).map((x) => `<li class="reveal"><div class="prose">${md(x.md)}</div></li>`).join('')}</ul></div>`;
}

const hero = c.hero;
const heroImg = 'img/16-kindle-dashboard-final.jpg';
const hd = dims[heroImg];
const cl = c.closing;
const vid = cl.video || {};

const railLinks = c.sections.map((s, i) => `<li><a href="#${esc(s.id)}" data-id="${esc(s.id)}"><span class="n">${pad(i)}</span><span>${esc(s.title)}</span></a></li>`).join('')
  + `<li><a href="#architecture" data-id="architecture"><span class="n">··</span><span>${esc(c.architecture.title)}</span></a></li>`
  + `<li><a href="#ai-workflow" data-id="ai-workflow"><span class="n">··</span><span>${esc(c.ai_workflow.title)}</span></a></li>`
  + `<li><a href="#closing" data-id="closing"><span class="n">··</span><span>${esc(cl.title)}</span></a></li>`;

document.getElementById('app').innerHTML = `
<main id="main" tabindex="-1">
  <section class="hero" aria-labelledby="top-h">
    <div class="container hero-grid">
      <div class="hero-copy">
        <p class="eyebrow">${esc(hero.eyebrow)}</p>
        <h1 id="top-h">${esc(hero.title)}</h1>
        <p class="subtitle">${esc(hero.subtitle)}</p>
        <ul class="stats">${hero.stats.map((s) => `<li class="stat"><strong class="grad">${esc(s.value)}</strong><span>${esc(s.label)}</span></li>`).join('')}</ul>
      </div>
      <div class="hero-photo"><img src="/${heroImg}" alt="The finished Kindle 4 e-ink dashboard showing calendar and weather" width="${hd[0]}" height="${hd[1]}" fetchpriority="high" decoding="async" /></div>
    </div>
  </section>

  <div class="container layout">
    <nav class="rail" aria-label="Steps">
      <button class="rail-toggle" type="button" aria-expanded="false" aria-controls="rail-panel">
        <span class="rail-lab">Steps<span class="cur" id="rail-cur" aria-hidden="true"></span></span>
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M3 6l5 5 5-5"/></svg>
      </button>
      <div class="rail-panel" id="rail-panel">
        <p class="rail-title">The walkthrough</p>
        <div class="rail-list-wrap"><span class="rail-track" aria-hidden="true"><span class="rail-fill"></span></span><ol class="rail-list">${railLinks}</ol></div>
      </div>
    </nav>
    <div class="steps" id="steps">${c.sections.map(step).join('')}</div>
  </div>

  <section class="block" id="architecture" aria-labelledby="arch-h">
    <div class="container arch-grid">
      <div class="block-head">
        <p class="kicker">Under the hood</p>
        <h2 id="arch-h">${esc(c.architecture.title)}</h2>
        <div class="prose">${md(c.architecture.body_md)}</div>
      </div>
      <figure class="arch-fig">${diagramSvg}</figure>
    </div>
  </section>

  <section class="block" id="ai-workflow" aria-labelledby="ai-h">
    <div class="container">
      <div class="block-head"><p class="kicker">Working with AI</p><h2 id="ai-h">${esc(c.ai_workflow.title)}</h2><div class="prose">${md(c.ai_workflow.intro_md)}</div></div>
      <div class="vs">${aiCol('Me', 'vs-me', c.ai_workflow.items)}${aiCol('Claude', 'vs-ai', c.ai_workflow.items)}</div>
    </div>
  </section>

  <section class="block closing" id="closing" aria-labelledby="close-h">
    <div class="container closing-grid">
      <div>
        <p class="kicker">Next</p>
        <h2 id="close-h">${esc(cl.title)}</h2>
        <div class="prose">${md(cl.body_md)}</div>
        <div class="cta-row">
          <a class="btn btn-lg" href="${safeUrl(cl.repo_url, REPO)}" target="_blank" rel="noopener noreferrer">
            <svg viewBox="0 0 16 16" width="20" height="20" aria-hidden="true" focusable="false"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.5 7.5 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/></svg>
            View the code on GitHub</a>
          <a class="btn btn-lg btn-ghost" href="${safeUrl(cl.portfolio_url, PORTFOLIO)}">Back to portfolio</a>
        </div>
        <p class="credits">Credits: jailbreak guides from <a href="https://kindlemodding.org" target="_blank" rel="noopener noreferrer">kindlemodding.org</a>, KUAL and MRPI from <a href="https://www.mobileread.com" target="_blank" rel="noopener noreferrer">MobileRead</a>, <a href="https://koreader.rocks" target="_blank" rel="noopener noreferrer">KOReader</a>, and weather data by <a href="https://open-meteo.com" target="_blank" rel="noopener noreferrer">Open-Meteo</a> (CC BY 4.0).</p>
      </div>
      <figure class="video-wrap">
        <video controls muted playsinline preload="metadata" poster="${safePath(vid.poster || 'img/video-poster.jpg')}" aria-label="${esc(vid.caption || 'KindleHack build video')}">
          <source src="${safePath(vid.src || 'video/kindlehack.mp4')}" type="video/mp4" />
        </video>
        <figcaption>${esc(vid.caption || '')}</figcaption>
      </figure>
    </div>
  </section>
</main>
<dialog class="lb" id="lb" aria-label="Image viewer">
  <div class="lb-inner">
    <button class="lb-btn lb-close" type="button" aria-label="Close image">&times;</button>
    <button class="lb-btn lb-prev" type="button" aria-label="Previous image">&lsaquo;</button>
    <img id="lb-img" alt="" />
    <p class="lb-cap" id="lb-cap"></p>
    <button class="lb-btn lb-next" type="button" aria-label="Next image">&rsaquo;</button>
  </div>
</dialog>`;

/* ---------- Lightbox (native modal dialog: focus trap, inert background, Esc) ---------- */
const lb = document.getElementById('lb');
const lbImg = document.getElementById('lb-img');
const lbCap = document.getElementById('lb-cap');
let cur = 0;
let opener = null;
function showImg(i) {
  cur = (i + allImages.length) % allImages.length;
  const im = allImages[cur];
  lbImg.src = im.src; lbImg.alt = im.alt; lbCap.textContent = im.caption || im.alt;
}
document.addEventListener('click', (e) => {
  const z = e.target.closest('.zoom');
  if (z) { opener = z; showImg(+z.dataset.i); lb.showModal(); lb.querySelector('.lb-close').focus(); document.documentElement.style.overflow = 'hidden'; return; }
  if (e.target === lb || e.target.classList.contains('lb-inner')) lb.close();
  if (e.target.closest('.lb-close')) lb.close();
  if (e.target.closest('.lb-prev')) showImg(cur - 1);
  if (e.target.closest('.lb-next')) showImg(cur + 1);
});
lb.addEventListener('keydown', (e) => {
  if (e.key === 'ArrowLeft') showImg(cur - 1);
  if (e.key === 'ArrowRight') showImg(cur + 1);
  // Explicit Tab trap as a safety net on top of showModal()
  if (e.key === 'Tab') {
    const f = [...lb.querySelectorAll('button')];
    const first = f[0], last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }
});
lb.addEventListener('close', () => { document.documentElement.style.overflow = ''; lbImg.removeAttribute('src'); opener?.focus(); });

/* ---------- Mobile rail toggle ---------- */
const toggle = document.querySelector('.rail-toggle');
const panel = document.getElementById('rail-panel');
toggle.addEventListener('click', () => {
  const open = toggle.getAttribute('aria-expanded') !== 'true';
  toggle.setAttribute('aria-expanded', String(open));
  panel.classList.toggle('open', open);
});
panel.addEventListener('click', (e) => { if (e.target.closest('a')) { toggle.setAttribute('aria-expanded', 'false'); panel.classList.remove('open'); } });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && panel.classList.contains('open') && !lb.open) { toggle.setAttribute('aria-expanded', 'false'); panel.classList.remove('open'); toggle.focus(); } });

/* ---------- Active step tracking (no motion, always on) ---------- */
const links = [...document.querySelectorAll('.rail a')];
const curLabel = document.getElementById('rail-cur');
const ids = links.map((a) => a.dataset.id);
function setActive(id) {
  links.forEach((a) => (a.dataset.id === id ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current')));
  const a = links.find((x) => x.dataset.id === id);
  curLabel.textContent = a ? a.querySelector('span:last-child').textContent : '';
}
ids.forEach((id) => {
  const el = document.getElementById(id);
  if (!el) return;
  ScrollTrigger.create({ trigger: el, start: 'top 45%', end: 'bottom 45%', onToggle: (self) => self.isActive && setActive(id) });
});

/* ---------- Motion (skipped entirely for prefers-reduced-motion) ---------- */
const mm = gsap.matchMedia();
mm.add('(prefers-reduced-motion: no-preference)', () => {
  // Hero entrance sequence
  gsap.set(['.hero .eyebrow', '.hero h1', '.hero .subtitle', '.hero .stat', '.hero-photo'], { autoAlpha: 0 });
  gsap.timeline({ defaults: { ease: 'power3.out', duration: 0.8 } })
    .to('.hero .eyebrow', { autoAlpha: 1, y: 0, startAt: { y: 16 } })
    .to('.hero h1', { autoAlpha: 1, y: 0, startAt: { y: 28 } }, '-=0.55')
    .to('.hero .subtitle', { autoAlpha: 1, y: 0, startAt: { y: 20 } }, '-=0.55')
    .to('.hero .stat', { autoAlpha: 1, y: 0, startAt: { y: 20 }, stagger: 0.08, duration: 0.6 }, '-=0.5')
    .to('.hero-photo', { autoAlpha: 1, scale: 1, startAt: { scale: 0.94 }, duration: 1 }, 0.2);

  // Hero photo drift: ScrollTrigger attached to a timeline
  gsap.timeline({ scrollTrigger: { trigger: '.hero', start: 'top top', end: 'bottom top', scrub: true } })
    .to('.hero-photo img', { y: 50, ease: 'none' });

  // Progress rail fill: one timeline scrubbed across the whole steps column
  gsap.timeline({ scrollTrigger: { trigger: '#steps', start: 'top 60%', end: 'bottom 60%', scrub: 0.3 } })
    .to('.rail-fill', { scaleY: 1, ease: 'none' });

  // Batched reveals
  const items = gsap.utils.toArray('.step-head, .step > .prose, .shot, .callout, .block-head, .vs-col li, .arch-fig, .video-wrap, .closing .cta-row');
  gsap.set(items, { autoAlpha: 0, y: 28 });
  ScrollTrigger.batch(items, {
    start: 'top 90%', once: true,
    onEnter: (batch) => gsap.to(batch, { autoAlpha: 1, y: 0, duration: 0.7, ease: 'power3.out', stagger: 0.1, overwrite: true }),
  });

  // Architecture diagram: nodes appear in order, arrows draw in
  const svg = document.getElementById('arch-svg');
  if (svg) {
    const g = (id) => svg.querySelector('#' + id);
    const arrows = svg.querySelectorAll('.d-arr .d-arrow');
    gsap.set(arrows, { strokeDasharray: 1, strokeDashoffset: 1, autoAlpha: 0 });
    gsap.set(svg.querySelectorAll('.d-arr text, .d-arr .d-lab-bg'), { autoAlpha: 0 });
    gsap.set(['d-net', 'd-machine', 'd-kindle'].map(g), { autoAlpha: 0 });
    gsap.timeline({ scrollTrigger: { trigger: svg, start: 'top 75%', once: true }, defaults: { ease: 'power2.out' } })
      .to(g('d-net'), { autoAlpha: 1, duration: 0.5 })
      .to(g('d-a1').querySelectorAll('.d-arrow'), { strokeDashoffset: 0, autoAlpha: 1, duration: 0.6 })
      .to(g('d-a1').querySelectorAll('text, .d-lab-bg'), { autoAlpha: 1, duration: 0.3 }, '-=0.2')
      .to(g('d-machine'), { autoAlpha: 1, duration: 0.6 })
      .to(g('d-a2').querySelectorAll('.d-arrow'), { strokeDashoffset: 0, autoAlpha: 1, duration: 0.6 })
      .to(g('d-a2').querySelectorAll('text, .d-lab-bg'), { autoAlpha: 1, duration: 0.3 }, '-=0.2')
      .to(g('d-kindle'), { autoAlpha: 1, duration: 0.6 });
  }
  return () => {}; // gsap.matchMedia reverts everything automatically
});
mm.add('(prefers-reduced-motion: reduce)', () => {
  gsap.set('.rail-fill', { scaleY: 1 });
});
window.addEventListener('pagehide', () => { ScrollTrigger.getAll().forEach((t) => t.kill()); mm.revert(); });
