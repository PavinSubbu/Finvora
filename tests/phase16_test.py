"""Phase 16 automated tests: Finvora 2.0 Aurora Finance redesign, Living Orb, intro, 6 themes & PWA.

Runs against an isolated temp SQLite database. Never touches expenses.db or production.
"""

import hashlib
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

REAL_DB = ROOT / "expenses.db"
REAL_HASH_BEFORE = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None

passed = 0
failed = 0
failures = []


def check(cond, label, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS - {label}")
    else:
        failed += 1
        msg = label + (f" ({detail})" if detail else "")
        failures.append(msg)
        print(f"FAIL - {msg}")


print("\n== 1. Aurora Finance Design System & 6 Themes ==")
aurora_css = (ROOT / "app" / "static" / "css" / "aurora.css").read_text(encoding="utf-8")
for tok in ("#F8F9FC", "#FFFFFF", "#5645DA", "#635BFF", "#52E5C2", "#FFAA89", "#75CFFF", "#15182B", "#087A58", "#BF4056", "#5141C4"):
    check(tok in aurora_css, f"Aurora token {tok} defined")
for theme in ("aurora", "ocean", "forest", "sunset", "midnight", "minimal"):
    check(f'data-finvora-theme="{theme}"' in aurora_css, f"Theme '{theme}' palette defined")
for font in ("Plus Jakarta Sans", "Inter", "Manrope"):
    check(font in aurora_css, f"Typography family '{font}' configured")
check("data-privacy-mode" in aurora_css, "Privacy mode masking CSS present")
check("prefers-reduced-motion: reduce" in aurora_css, "Reduced-motion CSS guard present")

print("\n== 2. Original Finvora Logo, Branding & PWA ==")
icon_svg = (ROOT / "app" / "static" / "icons" / "icon.svg").read_text(encoding="utf-8")
check("<svg" in icon_svg and "#5645DA" in icon_svg and "#52E5C2" in icon_svg, "Original Aurora Finvora F icon SVG present")
from config.branding import APP_TAGLINE
check(APP_TAGLINE == "Money in Motion", "config/branding.py tagline is 'Money in Motion'")
manifest = (ROOT / "app" / "static" / "manifest.webmanifest").read_text(encoding="utf-8")
check("Money in Motion" in manifest and "#5645DA" in manifest, "manifest.webmanifest updated for Finvora 2.0")
sw_js = (ROOT / "app" / "static" / "sw.js").read_text(encoding="utf-8")
check("finvora-public-shell-v5" in sw_js and "/static/css/aurora.css" in sw_js, "sw.js bumped to v5 and caches aurora shell")
check('"/demo"' in sw_js and '"/api/"' in sw_js, "sw.js excludes private routes")

print("\n== 3. Living Orb, Opening Intro & Personalization JS ==")
orb_js = (ROOT / "app" / "static" / "js" / "living_orb.js").read_text(encoding="utf-8")
check("prefersReducedMotion" in orb_js and "isLowPerfDevice" in orb_js, "Living Orb supports reduced motion & low-perf throttling")
check("pointerdown" in orb_js and "ripples" in orb_js, "Living Orb supports touch/pointer ripple physics")
check("warning" in orb_js and "expense" in orb_js and "complete" in orb_js, "Living Orb supports mood palettes")

intro_js = (ROOT / "app" / "static" / "js" / "intro.js").read_text(encoding="utf-8")
check("Skip intro" in intro_js and "Escape" in intro_js, "Opening intro supports skip button & Esc key")
check("finvoraReplayIntro" in intro_js and "finvora_intro_seen_v2" in intro_js, "Opening intro supports replay & first-launch detection")
check("Money in Motion" in intro_js and "prefersReducedMotion" in intro_js, "Opening intro shows tagline & respects reduced motion")

aurora_js = (ROOT / "app" / "static" / "js" / "aurora.js").read_text(encoding="utf-8")
for t in ("aurora", "ocean", "forest", "sunset", "midnight", "minimal"):
    check(f'"{t}"' in aurora_js, f"aurora.js supports theme '{t}'")
check("finvoraSetPrivacy" in aurora_js and "finvoraSetCompactOrb" in aurora_js, "aurora.js exposes privacy & compact orb toggles")

print("\n== 4. Rendered Finvora 2.0 Pages & Live Data ==")
with tempfile.TemporaryDirectory(prefix="finvora-p16-") as td:
    db_path = pathlib.Path(td) / "p16.db"
    env_b = {k: os.environ.get(k) for k in ("APP_ENV", "SECRET_KEY", "DATABASE_URL", "DB_AUTO_CREATE")}
    os.environ["APP_ENV"] = "development"
    os.environ["SECRET_KEY"] = "phase16-test-secret-key-" + "z" * 24
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ["DB_AUTO_CREATE"] = "true"
    try:
        from app import create_app
        app = create_app()
        app.config["TESTING"] = True
        c = app.test_client()

        login_html = c.get("/login").get_data(as_text=True)
        check("Money in Motion" in login_html and "aurora.css" in login_html, "Login page uses Finvora 2.0 Aurora shell")

        reg_html = c.get("/register").get_data(as_text=True)
        check("Money in Motion" in reg_html and "aurora.css" in reg_html, "Register page uses Finvora 2.0 Aurora shell")

        r = c.get("/demo", follow_redirects=False)
        check(r.status_code == 302, "Guest demo starts cleanly")

        dash = c.get("/dashboard").get_data(as_text=True)
        check("fv-hero-card" in dash and "data-living-orb" in dash and "living-orb-data" in dash, "Dashboard renders Aurora hero & real-data Living Orb")
        check("fv-insight-strip" in dash and "Aurora Insight" in dash, "Dashboard renders single real-data Aurora Insight")
        check("data-privacy-toggle" in dash, "Dashboard & topbar expose Privacy Toggle")
        check("finvoraOnboardingModal" in dash, "Dashboard includes 3-screen onboarding modal")
        check("fvQuickAddModal" in dash, "Bottom nav '+' opens Fast Transaction Entry sheet")
        for nav_label in (">Home</span>", ">Activity</span>", ">Insights</span>", ">More</span>"):
            check(nav_label in dash, f"5-tab bottom nav contains {nav_label}")

        sett = c.get("/settings").get_data(as_text=True)
        check("Appearance &amp; Personalization" in sett and "data-replay-intro" in sett, "Settings exposes 6 themes & Replay Intro")
        for t in ("aurora", "ocean", "forest", "sunset", "midnight", "minimal"):
            check(f'data-set-fv-theme="{t}"' in sett, f"Settings renders theme swatch '{t}'")

        sav = c.get("/savings").get_data(as_text=True)
        check("fv-milestone-row" in sav and "Achieved" in sav, "Savings page renders milestone achievement badges")
    finally:
        for k, v in env_b.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

real_hash_after = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
check(REAL_HASH_BEFORE == real_hash_after, "repository expenses.db unchanged")

print(f"\nSUMMARY: passed={passed} failed={failed}")
if failures:
    for f in failures:
        print("  FAIL:", f)
    sys.exit(1)
