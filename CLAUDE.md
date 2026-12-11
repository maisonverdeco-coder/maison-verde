# Site notes

- `index.html` at the root is the English page and the only file to edit by hand.
- `ru/ pl/ lt/ fr/ index.html` and `sitemap.xml` are generated. After ANY change to `index.html`, run:

      python3 seo/build_langs.py . seo/config.json

  and commit the regenerated files. The script sets per-language title/description/OG/canonical,
  hreflang, root-absolute asset paths (`/assets/...`, `/img/...`) and image width/height. It is idempotent.
- Per-language titles and descriptions live in `seo/config.json` (no long dashes).
- Asset paths in `index.html` must stay root-absolute, or the language copies lose their images.
