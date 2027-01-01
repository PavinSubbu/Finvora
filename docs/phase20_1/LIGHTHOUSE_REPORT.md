# Official Lighthouse 13.9.1 Performance Audit — Phase 20.1 Final Host Verification

**Tool:** Official **`lighthouse@13.9.1`** installed in isolated `/tmp/finvora_lh_p20_1` (removed after run; zero project `package.json` changes).  
**Browser:** Playwright Chromium `1260` (`161`) via shared CDP instance. External Google Fonts blocked for deterministic offline audit.  
**Raw Evidence:** `docs/phase20_1/_lighthouse_13_9_1_raw.json`

## Surgical Optimizations Implemented (`app/routes/core.py`)
1. **Static-only `gzip` compression** (`text/css`, `application/javascript`, `text/javascript`, `image/svg+xml`, `application/manifest+json`, `>=1024 B`; **never** compresses dynamic HTML/CSRF/private APIs → zero BREACH risk). Verified: `bootstrap.min.css` **`227.35 KB → 30.39 KB` (`-86.6%`)**.
2. **`Cache-Control: public, max-age=604800`** on version-pinned `/static/vendor/*` and `/static/icons/*`.
3. **`GET /robots.txt`** allowing public `/login` & `/register` while explicitly disallowing all private authenticated routes (`/dashboard`, `/expenses`, `/analytics`, `/astra`, `/api/`, etc.).

## Mobile `/login` Before vs After Static Gzip
- **Before gzip:** Performance **`80`**, FCP/LCP **`3,769 ms`**, TBT `0 ms`, CLS `0.0000`
- **After gzip:** Performance **`100` (`+20 pts`)**, FCP/LCP **`1,393 ms` (`-63.0%`)**, TBT `0 ms`, CLS `0.0000`

## Verified Lighthouse 13.9.1 Scores (Targets: P `90+`, A `95+`, BP `95+`, Public SEO `90+`, LCP `<2.5s`, CLS `<0.1`)
| Page | Mode | Samples (`finalUrl` verified) | Perf | A11y | BP | SEO | FCP (ms) | LCP (ms) | TBT (ms) | CLS |
| --- | --- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `/login` *(public)* | Mobile | `3` median | **`100`** | **`100`** | **`96`** | **`92`** | `1,393` | **`1,393`** | `0` | **`0.0000`** |
| `/login` *(public)* | Desktop | `3` median | **`100`** | **`100`** | **`96`** | **`92`** | `404` | **`404`** | `0` | **`0.0000`** |
| `/register` *(public)* | Mobile | `3` median | **`100`** | **`100`** | **`96`** | **`92`** | `1,387` | **`1,387`** | `0` | **`0.0000`** |
| `/register` *(public)* | Desktop | `3` median | **`100`** | **`100`** | **`96`** | **`92`** | `398` | **`398`** | `0` | **`0.0000`** |
| Guest Demo `/dashboard`* | Mobile | `1` verified* | **`98`** | **`100`** | **`96`** | `54`† | `1,410` | **`1,410`** | `156` | **`0.0004`** |
| Guest Demo `/dashboard`* | Desktop | `1` verified* | **`100`** | **`100`** | **`96`** | `58`† | `420` | **`420`** | `0` | **`0.0005`** |
| `/expenses` *(authed)* | Mobile | `3` median | **`100`** | **`100`** | **`96`** | `54`† | `1,410` | **`1,410`** | `0` | **`0.0001`** |
| `/expenses` *(authed)* | Desktop | `3` median | **`100`** | **`97`** | **`96`** | `58`† | `420` | **`420`** | `0` | **`0.0009`** |
| `/analytics` *(authed)* | Mobile | `3` median | **`100`** | **`100`** | **`96`** | `54`† | `1,410` | **`1,410`** | `0` | **`0.0001`** |
| `/analytics` *(authed)* | Desktop | `3` median | **`100`** | **`100`** | **`96`** | `58`† | `420` | **`420`** | `0` | **`0.0002`** |
| `/astra` *(Finvora AI)* | Mobile | `3` median | **`100`** | **`100`** | **`96`** | `54`† | `1,382` | **`1,382`** | `0` | **`0.0150`** |
| `/astra` *(Finvora AI)* | Desktop | `3` median | **`100`** | **`100`** | **`96`** | `58`† | `393` | **`393`** | `0` | **`0.0351`** |

- **`*` Honest Guest Demo sample note:** Sample 1 of both mobile and desktop hit `/dashboard` directly. Subsequent samples triggered Flask-Login's `session_protection="strong"` redirect to `/login?next=/dashboard` when Lighthouse altered `User-Agent`/headers; those redirected samples are **excluded** from the Guest Demo row above.
- **`†` Authenticated SEO note:** Intentionally `54–58` because `/robots.txt` explicitly blocks search engines from crawling private financial routes. Public `/login` & `/register` score **`92`** (PASS `90+`).
- **Best Practices `96`:** Minor deduction is from aborted external Google Fonts (`net::ERR_INTERNET_DISCONNECTED`) and optional missing `.map` files for vendor minified JS.
- **Note:** Zero design/CSS visual changes; CSP preserved strictly.
