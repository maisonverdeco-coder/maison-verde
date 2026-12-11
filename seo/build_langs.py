#!/usr/bin/env python3
"""SEO build for one-page multilingual sites.

Takes the site's root index.html (English, the file people edit) and:
  1. makes asset paths root-absolute (img/x.jpg -> /img/x.jpg) so copies in /ru/ etc. work,
  2. writes the SEO head block (hreflang, og:locale, robots, preload) between markers,
  3. sets title/description/OG/canonical for English,
  4. adds width/height to <img> tags that point at local files (less layout shift),
  5. writes /<lang>/index.html copies with translated head and window.PAGE_LANG,
  6. writes sitemap.xml with hreflang alternates.

Safe to run again after any edit of index.html: every step is idempotent.
Usage: python3 build_langs.py <site-dir> <config.json>
"""
import html, json, os, re, sys

try:
    from PIL import Image
except Exception:  # Pillow is optional; without it width/height are skipped
    Image = None

LOCALE = {'en': 'en_US', 'ru': 'ru_RU', 'pl': 'pl_PL', 'lt': 'lt_LT', 'fr': 'fr_FR', 'uk': 'uk_UA'}
START, END = '<!-- seo:i18n -->', '<!-- /seo:i18n -->'


def esc(s):
    return html.escape(s, quote=True)


def url_for(cfg, l):
    return cfg['root'] + ('' if l == 'en' else l + '/')


def set_tag(doc, pattern, new, after=None):
    """Replace the first tag matching pattern in <head>, or insert new after `after` marker."""
    head_end = doc.find('</head>')
    head, rest = doc[:head_end], doc[head_end:]
    if re.search(pattern, head, re.I):
        head = re.sub(pattern, lambda m: new, head, count=1, flags=re.I)
    elif new:
        i = head.find(END)
        head = head[:i + len(END)] + '\n' + new + head[i + len(END):]
    return head + rest


def set_head(doc, cfg, l):
    s = cfg['strings'][l]
    title, desc = s['title'], s['desc']
    ogt, ogd = s.get('og_title', title), s.get('og_desc', desc)
    u = url_for(cfg, l)
    doc = re.sub(r'<html\b[^>]*>', lambda m: re.sub(r'lang="[^"]*"', f'lang="{l}"', m.group(0)), doc, count=1)
    doc = set_tag(doc, r'<title>.*?</title>', f'<title>{esc(title)}</title>')
    doc = set_tag(doc, r'<meta name="description"[^>]*>', f'<meta name="description" content="{esc(desc)}">')
    doc = set_tag(doc, r'<link rel="canonical"[^>]*>', f'<link rel="canonical" href="{u}">')
    doc = set_tag(doc, r'<meta property="og:title"[^>]*>', f'<meta property="og:title" content="{esc(ogt)}">')
    doc = set_tag(doc, r'<meta property="og:description"[^>]*>', f'<meta property="og:description" content="{esc(ogd)}">')
    doc = set_tag(doc, r'<meta property="og:url"[^>]*>', f'<meta property="og:url" content="{u}">')
    doc = set_tag(doc, r'<meta name="twitter:title"[^>]*>', f'<meta name="twitter:title" content="{esc(ogt)}">')
    doc = set_tag(doc, r'<meta name="twitter:description"[^>]*>', f'<meta name="twitter:description" content="{esc(ogd)}">')
    return doc


def seo_block(cfg, l):
    langs = cfg['langs']
    out = [START]
    for x in langs:
        out.append(f'<link rel="alternate" hreflang="{x}" href="{url_for(cfg, x)}">')
    out.append(f'<link rel="alternate" hreflang="x-default" href="{cfg["root"]}">')
    out.append(f'<meta property="og:locale" content="{LOCALE[l]}">')
    for x in langs:
        if x != l:
            out.append(f'<meta property="og:locale:alternate" content="{LOCALE[x]}">')
    for tag in cfg.get('extra_head', []):
        out.append(tag)
    js = ("window.__langUrl=function(l){try{var p=l==='en'?'/':'/'+l+'/';"
          "var q=location.search.replace(/([?&])lang=[a-z]{2}(&|$)/,'$1').replace(/[?&]$/,'');"
          "if(location.pathname!==p)history.replaceState(history.state,'',p+q+location.hash)}catch(e){}};")
    if cfg.get('title_map'):
        js = 'window.SEO_T=' + json.dumps({x: [cfg['strings'][x]['title'], cfg['strings'][x]['desc']] for x in langs}, ensure_ascii=False) + ';' + js
    if l != 'en':
        js = f"window.PAGE_LANG='{l}';window.TITLE_EN={json.dumps(cfg['strings']['en']['title'])};" + js
    out.append(f'<script>{js}</script>')
    out.append(END)
    return '\n'.join(out)


def put_block(doc, block):
    doc = re.sub(re.escape(START) + r'.*?' + re.escape(END) + r'\n?', '', doc, flags=re.S)
    head_end = doc.find('</head>')
    head = doc[:head_end]
    # old og:locale tags now live in the block
    head = re.sub(r'<meta property="og:locale(:alternate)?"[^>]*>\n?', '', head)
    m = re.search(r'<meta name="viewport"[^>]*>\n?', head)
    i = m.end() if m else head.find('>', head.find('<head')) + 1
    head = head[:i] + block + '\n' + head[i:]
    return head + doc[head_end:]


def abs_paths(doc, dirs):
    pat = r'''(["'(`])(%s)/''' % '|'.join(map(re.escape, dirs))
    return re.sub(pat, r'\1/\2/', doc)


def img_sizes(doc, site):
    if not Image:
        return doc

    def fix(m):
        tag = m.group(0)
        if re.search(r'\swidth=', tag) or '${' in tag:
            return tag
        src = re.search(r'\ssrc="(/[^"?#]+)', tag)
        if not src:
            return tag
        p = os.path.join(site, src.group(1).lstrip('/'))
        if not os.path.isfile(p) or p.endswith('.svg'):
            return tag
        try:
            w, h = Image.open(p).size
        except Exception:
            return tag
        return tag[:-1].rstrip('/').rstrip() + f' width="{w}" height="{h}">'
    doc = re.sub(r'<img\b[^>]*>', fix, doc)
    if ':where(img[width][height])' not in doc:
        # zero-specificity guard: keeps the aspect ratio wherever CSS doesn't set a height
        doc = doc.replace('</head>', '<style>:where(img[width][height]){width:auto;height:auto}</style>\n</head>', 1)
    return doc


def patch(doc, cfg):
    for old, new in cfg.get('patches', []):
        if new in doc:
            continue
        if doc.count(old) != 1:
            sys.exit(f'patch target not found exactly once: {old[:80]!r} ({doc.count(old)})')
        doc = doc.replace(old, new)
    return doc


def main(site, cfg_path):
    cfg = json.load(open(cfg_path, encoding='utf-8'))
    src_p = os.path.join(site, 'index.html')
    doc = open(src_p, encoding='utf-8').read()
    doc = abs_paths(doc, cfg['dirs'])
    doc = patch(doc, cfg)
    doc = img_sizes(doc, site)
    doc = put_block(doc, seo_block(cfg, 'en'))
    doc = set_head(doc, cfg, 'en')
    for tag in cfg.get('ensure_head', []):
        key = re.match(r'<(\w+) (?:name|property)="([^"]+)"', tag)
        doc = set_tag(doc, r'<%s (?:name|property)="%s"[^>]*>' % (key.group(1), re.escape(key.group(2))), tag)
    open(src_p, 'w', encoding='utf-8').write(doc)
    for l in cfg['langs']:
        if l == 'en':
            continue
        d = put_block(doc, seo_block(cfg, l))
        d = set_head(d, cfg, l)
        os.makedirs(os.path.join(site, l), exist_ok=True)
        open(os.path.join(site, l, 'index.html'), 'w', encoding='utf-8').write(d)
    # sitemap
    today = cfg.get('lastmod')
    alts = ''.join(f'\n    <xhtml:link rel="alternate" hreflang="{x}" href="{url_for(cfg, x)}"/>' for x in cfg['langs'])
    alts += f'\n    <xhtml:link rel="alternate" hreflang="x-default" href="{cfg["root"]}"/>'
    urls = ''.join(f'\n  <url>\n    <loc>{url_for(cfg, l)}</loc>\n    <lastmod>{today}</lastmod>{alts}\n  </url>' for l in cfg['langs'])
    for extra in cfg.get('sitemap_extra', []):
        urls += f'\n  <url>\n    <loc>{extra}</loc>\n    <lastmod>{today}</lastmod>\n  </url>'
    open(os.path.join(site, 'sitemap.xml'), 'w').write(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:xhtml="http://www.w3.org/1999/xhtml">' + urls + '\n</urlset>\n')
    print('ok', site, cfg['langs'])


if __name__ == '__main__':
    main(*sys.argv[1:3])
