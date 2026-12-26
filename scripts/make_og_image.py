#!/usr/bin/env python3
"""Draw public/og-image.png (1200 x 627), the picture LinkedIn, WhatsApp and others show when someone shares a link.

Run after changing the wording or the brand colours, then commit the PNG:
    python scripts/make_og_image.py
Needs the dev tools (npm ci, pip install -r requirements-dev.txt, Playwright's Chromium).
"""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from assemble import font_css  # noqa: E402  the same bundled fonts as the site

LOGO = open(os.path.join(ROOT, 'src', 'logo.svg'), encoding='utf-8').read().replace('width="26" height="26"', 'width="64" height="64"')
SECTORS = ['Sales', 'Sport', 'Fashion', 'Politics', 'Finance', 'Healthcare']

HTML = '''<!doctype html><html><head><meta charset="utf-8"><style>%(fonts)s
*{box-sizing:border-box;margin:0}
body{width:1200px;height:627px;overflow:hidden;font-family:"Source Sans 3",sans-serif;color:#fff;
  background:radial-gradient(900px 520px at 88%% 8%%,#2d3a7a 0,rgba(45,58,122,0) 70%%),linear-gradient(135deg,#0b1024 0%%,#1c2452 60%%,#141b40 100%%)}
.wrap{position:absolute;inset:0;padding:64px 72px;display:flex;flex-direction:column}
.brand{display:flex;align-items:center;gap:18px;font:700 40px/1 "Source Serif 4",serif;letter-spacing:.01em}
h1{font:700 64px/1.08 "Source Serif 4",serif;margin:56px 0 22px;max-width:720px}
h1 span{color:#3fd6c6}
p{font-size:29px;color:#c7cdea;max-width:700px;line-height:1.35}
.chips{display:flex;gap:12px;margin-top:auto;flex-wrap:wrap}
.chip{font:600 22px/1 "Source Sans 3",sans-serif;padding:11px 18px;border-radius:99px;border:1px solid rgba(255,255,255,.22);background:rgba(255,255,255,.06);color:#e6e9f7}
.url{position:absolute;right:72px;top:74px;font:500 24px/1 "JetBrains Mono",monospace;color:#3fd6c6}
.code{position:absolute;right:72px;top:200px;width:300px;padding:22px 24px;border-radius:16px;background:#0a0f22;border:1px solid rgba(255,255,255,.12);
  font:500 21px/1.6 "JetBrains Mono",monospace;color:#c7cdea;box-shadow:0 20px 50px rgba(0,0,0,.35)}
.k{color:#7aa2ff}.ok{margin-top:12px;color:#54d6a1;font-family:"Source Sans 3",sans-serif;font-weight:700;font-size:22px}
</style></head><body><div class="wrap">
<div class="brand">%(logo)s GageQuery</div>
<h1>Learn SQL <span>free</span>,<br>right in your browser</h1>
<p>17 modules &middot; 108 exercises &middot; 6 datasets<br>No sign-up. Nothing to install.</p>
<div class="chips">%(chips)s</div>
</div>
<div class="url">gagequery.pages.dev</div>
<div class="code"><span class="k">SELECT</span> category,<br>&nbsp;&nbsp;COUNT(*) <span class="k">AS</span> n<br><span class="k">FROM</span> products<br><span class="k">GROUP BY</span> category;<div class="ok">&#10003; Correct</div></div>
</body></html>'''


def main():
    from playwright.sync_api import sync_playwright
    html = HTML % dict(fonts=font_css(), logo=LOGO, chips=''.join('<span class="chip">%s</span>' % s for s in SECTORS))
    out = os.path.join(ROOT, 'public', 'og-image.png')
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={'width': 1200, 'height': 627}, device_scale_factor=1)
        page.set_content(html)
        page.evaluate('document.fonts.ready')
        page.wait_for_timeout(300)
        page.screenshot(path=out)
        b.close()
    print('wrote', out, os.path.getsize(out) // 1024, 'KB')


if __name__ == '__main__':
    main()
