# SVG

Safe figure:

<svg viewBox="0 0 120 40" width="120" height="40" role="img">
<title>Safe box</title>
<rect x="2" y="2" width="116" height="36" rx="6" fill="#7c3aed"/>
<text x="14" y="26" fill="#ffffff" font-size="14">hello</text>
</svg>

Untitled decorative:

<svg viewBox="0 0 10 10" width="10" height="10">
<circle cx="5" cy="5" r="4" fill="currentColor"/>
</svg>

Hostile:

<svg viewBox="0 0 10 10" onload="alert(1)">
<script>alert(2)</script>
<foreignObject><div>x</div></foreignObject>
<animate attributeName="href" values="javascript:alert(3)"/>
<a xlink:href="javascript:alert(4)"><rect width="5" height="5" style="fill:url(javascript:alert(5))"/></a>
<use href="data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="/>
</svg>

![Pipeline](figs/pipeline.svg){ .inline }
