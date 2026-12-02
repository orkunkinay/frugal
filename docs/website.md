# Frugal project website

The static entry point is [index.html](../index.html). The site is designed for [orkunkinay.github.io/frugal](https://orkunkinay.github.io/frugal/). It makes no third-party requests during normal browsing. Fonts, scripts, illustrations and benchmark data are served with the page.

## Preview locally

From the parent of the `frugal` checkout:

```sh
python3 -m http.server 8000 --bind 127.0.0.1
```

Open [http://127.0.0.1:8000/frugal/](http://127.0.0.1:8000/frugal/). This exercises the same path prefix as GitHub Pages. From the checkout itself, serve the same way and open `/`. The HTTP preview is needed for browser module loading and the benchmark data request.

## Publish with GitHub Pages

When publication is authorized, push the reviewed changes to the public `orkunkinay/frugal` repository. In **Settings → Pages**, select **Deploy from a branch**, choose **main** and **/ (root)**, then save. The root `.nojekyll` file keeps this a static site. GitHub Pages serves files from the configured publishing root, so review what is tracked before pushing. [Official GitHub Pages instructions](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

Once GitHub reports a successful deployment, open the exact project URL and check the illustration, simulator, replay selector, sharing image, GitHub documentation links and copy buttons. Asset paths are relative to the project root. The canonical URL and social sharing image use absolute public URLs.

## Maintain the evidence

- Use [the capability status](status.md), [the skill instructions](../SKILL.md) and [the benchmark methodology](../benchmarks/README.md) when updating project claims.
- The website reads [benchmarks/results.json](../benchmarks/results.json) directly. Run `python3 benchmarks/run.py` and review changed figures before committing a new snapshot. Update the clearly labeled default figures in `index.html` too. They appear if scripts or benchmark data are unavailable.
- Keep Ambleout’s reported allowance incident, separately measured production window, controlled replay with simulated delivery, and workload projections distinct. Update the narrative from the [case study](ambleout.md), the [live counters](../benchmarks/fixtures/ambleout/vercel.json), and the [replay evidence](../benchmarks/fixtures/ambleout/replay.json).
- The Ambleout case study uses the official AmbleOut dark lockup from the application’s brand assets. The before-and-after diagrams describe the serving patterns in the case study.
- The cost simulator uses the dated `cloudflare-workers-paid` profile from the [pricing catalog](../pricing/catalog.json). When the displayed rates, allowances or retrieval date change, update the JavaScript assumptions, pricing disclosure and default figures together. New unrelated profiles leave the simulator files alone.
- Open [the social card source](website/social-card.html) in the local preview at 1200 × 630 to regenerate [the branded share image](../assets/frugal/social.png). Local font licenses are beside their binaries in `assets/frugal/`.

## Verification

Run `python3 -m unittest discover -s tests` to check local links and assets, fallback benchmark numbers, and agreement with the dated pricing snapshot. The site was also exercised in Chromium, Firefox and WebKit at 320, 390, 768, 1024 and 1440 pixels. Browser checks covered keyboard navigation, reduced motion, the three interactive demos, replay selection and the JavaScript-disabled fallback. The copy buttons were checked against the browser clipboard in Chromium. Automated axe checks reported no violations on the tested desktop and mobile views.

The local test loaded about 152 kB of page and asset response bodies across 11 same-origin files. This is a payload observation, not a claim about production load times. GitHub Pages publication and its live social-card fetch are verified after deployment.

## Visual reference

- [Desktop screenshot](website/desktop.webp)
- [Mobile screenshot](website/mobile.webp)
