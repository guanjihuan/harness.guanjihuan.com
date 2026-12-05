"""临时走查：三版 × 多视口 × 七页的横向溢出、裁切与顶栏重叠。

不进 verify 链；用于语言入口与中英对照版式的响应式复查。
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))

from console import setup

setup()

import serve
from render.content import load_yaml

ROOT = serve.ROOT
VOLUMES = load_yaml('content/volumes.yaml')
PAGES = ['pg-hero'] + ['pg-vol-%s' % v['id'] for v in VOLUMES
                       if v.get('id') and v['id'] != 'apx'] + ['pg-apx']
WIDTHS = [320, 360, 375, 390, 414, 440, 441, 480, 560, 640, 700,
          768, 900, 1024, 1280, 1440, 1920]
PATHS = {'zh': '/index.html', 'en': '/en/index.html', 'both': '/zh-en/index.html'}

PROBE = r"""() => {
  const vw = document.documentElement.clientWidth;
  const de = document.documentElement;
  const out = {overflow: [], clipped: [], topbar: null};
  const hiddenAncestor = el => {
    for (let n = el; n && n !== document.body; n = n.parentElement) {
      const cs = getComputedStyle(n);
      if (cs.visibility === 'hidden' || cs.display === 'none') return true;
      if (n.hasAttribute && n.hasAttribute('hidden')) return true;
      if (cs.position === 'fixed' && cs.transform !== 'none') {
        const m = new DOMMatrixReadOnly(cs.transform);
        if (Math.abs(m.m41) > 2) return true;
      }
    }
    return false;
  };
  const selector = el => {
    let s = el.tagName.toLowerCase();
    if (el.id) s += '#' + el.id;
    if (el.className && typeof el.className === 'string')
      s += '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.');
    return s;
  };
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (r.right > vw + 1.5 || r.left < -1.5) {
      if (hiddenAncestor(el)) continue;
      out.overflow.push({sel: selector(el), left: Math.round(r.left),
                         right: Math.round(r.right), w: Math.round(r.width),
                         txt: (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 48)});
    }
    const cs = getComputedStyle(el);
    if (cs.overflow === 'visible' && cs.textOverflow !== 'ellipsis') continue;
    if (el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 0) {
      if (hiddenAncestor(el)) continue;
      out.clipped.push({sel: selector(el), need: el.scrollWidth, have: el.clientWidth,
                        txt: (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 48)});
    }
  }
  const brand = document.querySelector('.topbar .brand');
  const actions = document.querySelector('.topbar .actions');
  const lang = document.getElementById('langToggle');
  const theme = document.getElementById('themeBtn');
  const search = document.querySelector('.searchbox');
  const rect = el => el ? (r => ({l: Math.round(r.left), r: Math.round(r.right),
                                  w: Math.round(r.width), display: getComputedStyle(el).display}))(
                                  el.getBoundingClientRect()) : null;
  out.topbar = {sw: de.scrollWidth, iw: window.innerWidth,
                brand: rect(brand), actions: rect(actions), lang: rect(lang),
                theme: rect(theme), search: rect(search),
                overlap: !!(brand && actions && brand.getBoundingClientRect().right >
                            actions.getBoundingClientRect().left + 1)};
  return out;
}"""


def compact(items):
    seen = set()
    out = []
    for x in items:
        key = (x['sel'], x.get('txt', ''))
        if key in seen:
            continue
        seen.add(key)
        out.append(x)
    return out[:12]


async def main():
    results = []
    async with serve.session() as (b, base):
        for name, path in PATHS.items():
            for w in WIDTHS:
                pg = await serve.new_page(b, viewport={'width': w, 'height': 900})
                errors = []
                pg.on('pageerror', lambda e: errors.append(str(e)))
                await pg.goto(base + path, wait_until='load')
                for pid in PAGES:
                    exists = await pg.evaluate(
                        "(pid) => !!document.getElementById(pid)", pid)
                    if not exists:
                        raise SystemExit('缺少页 ' + pid)
                    await pg.evaluate("""(pid) => {
                      [...document.querySelectorAll('.page[data-page]')].forEach(s => {
                        s.hidden = (s.id !== pid);
                      });
                      window.scrollTo(0, 0);
                    }""", pid)
                    await pg.wait_for_timeout(40)
                    d = await pg.evaluate(PROBE)
                    results.append({'lang': name, 'w': w, 'page': pid, **d})
                if errors:
                    results.append({'lang': name, 'w': w, 'page': 'js', 'errors': errors})
                await pg.close()

    bad = [r for r in results if r.get('overflow') or r.get('clipped')
           or (r.get('topbar') or {}).get('overlap') or r.get('errors')]
    print('测量 %d 组；有问题的 %d 组' % (len(results), len(bad)))
    for r in bad:
        tb = r.get('topbar') or {}
        print('\n== %s %dpx %s%s' % (
            r['lang'], r['w'], r['page'],
            ' [顶栏重叠]' if tb.get('overlap') else ''))
        if r.get('overflow'):
            print('  溢出:', json.dumps(compact(r['overflow']), ensure_ascii=False))
        if r.get('clipped'):
            print('  裁切:', json.dumps(compact(r['clipped']), ensure_ascii=False))
        if r.get('errors'):
            print('  JS:', r['errors'][:2])
        if tb.get('overlap'):
            print('  顶栏:', json.dumps(tb, ensure_ascii=False))

    out = os.path.join(ROOT, 'shots', 'current', 'responsive-all.json')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False)
    print('\n详细结果：', out)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
