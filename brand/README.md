# owa-piggy visual identity

The rounded pixel snout and lowercase GohuFont Regular 11 wordmark form the primary lockup. Use the snout on its own at icon sizes. Pair it with `owa-tools` when presenting both projects together.

| Use | Files |
| --- | --- |
| Primary lockup on light backgrounds | [SVG](owa-piggy.svg) · [transparent PNG](owa-piggy.png) |
| Primary lockup on dark backgrounds | [SVG](owa-piggy-reverse.svg) · [transparent PNG](owa-piggy-reverse.png) |
| Companion lockup with `owa-tools` | [light background SVG](owa-suite.svg) · [PNG](owa-suite.png) · [dark background SVG](owa-suite-reverse.svg) · [PNG](owa-suite-reverse.png) |
| Standalone snout | [light background SVG](snout.svg) · [512 px PNG](snout.png) · [dark background SVG](snout-reverse.svg) · [512 px PNG](snout-reverse.png) |
| macOS launcher icon | [SVG](macos-launcher.svg) · [packaged PNG](../scripts/owa-piggy.png) |
| GitHub social preview | [1280 × 640 PNG](github-social.png) · [editable SVG](github-social.svg) |
| Web favicon | [theme-aware SVG](favicon.svg) · [ICO](favicon.ico) · [16 px PNG](favicon-16.png) · [32 px PNG](favicon-32.png) · [48 px PNG](favicon-48.png) |
| Interactive terminal | [three-line Unicode mark](terminal.txt) · [ASCII fallback](terminal-ascii.txt) |

## GitHub and the web

For a GitHub README header, use the matching light and dark variants. If the README lives at the repository root, this block uses the paths above.

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/owa-piggy-reverse.svg">
  <img src="brand/owa-piggy.svg" alt="owa-piggy" width="292" height="64">
</picture>
```

Upload `github-social.png` under **Settings → Social preview**. [GitHub social preview documentation](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/customizing-your-repositorys-social-media-preview)

For a website, serve `favicon.ico` and `favicon.svg` together. The SVG adapts to the browser's light or dark preference.

```html
<link rel="icon" href="/favicon.ico" sizes="16x16 32x32 48x48">
<link rel="icon" href="/favicon.svg" type="image/svg+xml" sizes="any">
```

## Presentations and terminal

Use the SVG lockup in slides or the transparent PNG if the slide editor needs a raster image. Keep the original aspect ratio. For raster exports at custom sizes, an integer multiple of the SVG viewBox keeps the pixel edges even.

The terminal mark is eight cells wide by three lines high in a terminal that supports Unicode block characters. Use `(oo)` for an ASCII or single-line display. Keep the `owa-piggy` text label alongside the mark in interactive screens.

The wordmarks use Regular 11 glyphs from Hugo Chargois's GohuFont, released under the WTFPL. The SVGs contain fixed paths and require no font installation. [GohuFont](https://font.gohu.org/)
