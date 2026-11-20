// Inline SVG architecture diagram. No inline style attributes (CSP-friendly); styled in style.css.
export const diagramSvg = `
<svg id="arch-svg" viewBox="0 0 420 850" role="img" aria-labelledby="arch-t arch-d" xmlns="http://www.w3.org/2000/svg">
  <title id="arch-t">KindleHack architecture</title>
  <desc id="arch-d">Google Calendar iCal and Open-Meteo feed over the internet into an always-on machine (Termux or PC) that fetches and caches the data, renders a 600 by 800 PNG and serves only that PNG over HTTP. Over home Wi-Fi with plain HTTP, a Kindle 4 runs loop.sh, which uses wget every 5 minutes, then eips to draw the image.</desc>
  <defs>
    <linearGradient id="dg" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="850"><stop offset="0" stop-color="#00d9ff"/><stop offset="1" stop-color="#7c3aed"/></linearGradient>
    <marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M1 1 L9 5 L1 9 Z" class="d-head"/></marker>
  </defs>

  <g class="d-grp" id="d-net">
    <rect class="d-zone" x="10" y="8" width="400" height="132" rx="16"/>
    <text class="d-zone-label" x="26" y="32">THE INTERNET</text>
    <rect class="d-node" x="24" y="48" width="178" height="72" rx="12"/>
    <text class="d-t" x="113" y="79" text-anchor="middle">Google Calendar</text>
    <text class="d-s" x="113" y="100" text-anchor="middle">private iCal feed</text>
    <rect class="d-node p" x="218" y="48" width="178" height="72" rx="12"/>
    <text class="d-t" x="307" y="79" text-anchor="middle">Open-Meteo</text>
    <text class="d-s" x="307" y="100" text-anchor="middle">free weather API</text>
  </g>

  <g class="d-grp d-arr" id="d-a1">
    <path class="d-arrow" pathLength="1" d="M113 120 V160 H210 V204" marker-end="url(#ah)"/>
    <path class="d-arrow" pathLength="1" d="M307 120 V160 H210"/>
    <rect class="d-lab-bg" x="222" y="150" width="62" height="20" rx="4"/>
    <text class="d-lab" x="228" y="164">HTTPS</text>
  </g>

  <g class="d-grp" id="d-machine">
    <rect class="d-zone d-zone-h" x="10" y="206" width="400" height="320" rx="16"/>
    <text class="d-zone-label" x="26" y="230">ALWAYS-ON MACHINE · TERMUX OR PC</text>
    <rect class="d-node" x="50" y="248" width="320" height="64" rx="12"/>
    <text class="d-t" x="210" y="275" text-anchor="middle">Fetch + cache</text>
    <text class="d-s" x="210" y="296" text-anchor="middle">calendar and weather, with fallbacks</text>
    <path class="d-arrow" d="M210 312 V338" marker-end="url(#ah)"/>
    <rect class="d-node" x="50" y="342" width="320" height="64" rx="12"/>
    <text class="d-t" x="210" y="369" text-anchor="middle">Render 600x800 PNG</text>
    <text class="d-s" x="210" y="390" text-anchor="middle">greyscale, sized to the e-ink screen</text>
    <path class="d-arrow" d="M210 406 V432" marker-end="url(#ah)"/>
    <rect class="d-node p" x="50" y="436" width="320" height="72" rx="12"/>
    <text class="d-t" x="210" y="466" text-anchor="middle">HTTP server</text>
    <text class="d-s" x="210" y="488" text-anchor="middle">serves only the PNG, nothing else</text>
  </g>

  <g class="d-grp d-arr" id="d-a2">
    <path class="d-arrow" pathLength="1" d="M210 508 V636" marker-end="url(#ah)"/>
    <rect class="d-lab-bg" x="222" y="556" width="168" height="40" rx="4"/>
    <text class="d-lab" x="228" y="572">home Wi-Fi</text>
    <text class="d-lab" x="228" y="589">plain HTTP, LAN only</text>
  </g>

  <g class="d-grp" id="d-kindle">
    <rect class="d-zone d-zone-h" x="10" y="640" width="400" height="200" rx="16"/>
    <text class="d-zone-label" x="26" y="664">KINDLE 4</text>
    <rect class="d-node" x="50" y="680" width="320" height="64" rx="12"/>
    <text class="d-t" x="210" y="707" text-anchor="middle">loop.sh</text>
    <text class="d-s" x="210" y="728" text-anchor="middle">wget the PNG every 5 min</text>
    <path class="d-arrow" d="M210 744 V762" marker-end="url(#ah)"/>
    <rect class="d-node p" x="50" y="766" width="320" height="58" rx="12"/>
    <text class="d-t" x="210" y="791" text-anchor="middle">eips</text>
    <text class="d-s" x="210" y="811" text-anchor="middle">draws the image on e-ink</text>
  </g>
</svg>`;
