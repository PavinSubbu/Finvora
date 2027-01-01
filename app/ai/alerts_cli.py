"""Safe on-demand local CLI for scheduled smart-alert generation.

Example:
    .venv/bin/python -m ai.alerts_cli --all
    .venv/bin/python -m ai.alerts_cli --user-id 1

This is an explicit CLI command only; no background scheduler is started by
Flask or Gunicorn. It refuses production environments by default.
"""

import argparse
import json
import os
import sys
from datetime import date


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Generate Finvora AI smart alerts for local users."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="Process all active users")
    group.add_argument("--user-id", type=int, help="Process one user id")
    group.add_argument("--email", help="Process one user email")
    parser.add_argument("--today", help="Override local date (YYYY-MM-DD)")
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="Explicitly allow running outside development (not recommended)",
    )
    args = parser.parse_args(argv)

    env = (os.environ.get("APP_ENV", "development") or "development").strip().lower()
    if (env == "production" or os.environ.get("RENDER", "").lower() == "true") and not args.allow_production:
        print(
            "Refusing to run alert generation in production environment.",
            file=sys.stderr,
        )
        return 2
    if args.today:
        try:
            override_today = date.fromisoformat(args.today)
        except ValueError:
            print("Invalid --today date; use YYYY-MM-DD.", file=sys.stderr)
            return 2
    else:
        override_today = None

    from app import create_app  # noqa: E402
    from app.ai.alerts_engine import refresh_alerts  # noqa: E402
    from app.models import User  # noqa: E402

    app = create_app()
    results = []
    with app.app_context():
        if args.user_id is not None:
            users = User.query.filter_by(id=args.user_id, is_active=True).all()
        elif args.email:
            users = User.query.filter_by(email=args.email, is_active=True).all()
        else:
            users = User.query.filter_by(is_active=True).all()
        for user in users:
            result = refresh_alerts(user.id, today=override_today)
            results.append(
                {
                    "user_id": user.id,
                    "created": result["created"],
                    "updated": result["updated"],
                    "unread_count": result["unread_count"],
                }
            )
    print(json.dumps({"processed_users": len(results), "results": results}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
