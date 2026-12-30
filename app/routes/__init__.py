"""Route registration for Finvora."""

from flask import Flask


def register_routes(app: Flask) -> None:
    """Register core routes, hooks, blueprints, aliases, and cache invalidation hooks."""
    from app.ai.insights_cache import register_cache_invalidation
    from app.routes.astra import astra_page
    from app.routes.astra import bp as astra_bp
    from app.routes.astra_insights import bp as astra_insights_bp
    from app.routes.astra_insights import insights_page
    from app.routes.core import register_core_routes
    from app.routes.demo import bp as demo_bp
    from app.routes.phase9 import bp as phase9_bp
    from app.routes.receipts import bp as receipts_bp
    from app.routes.recurring import bp as recurring_bp
    from app.routes.statements import bp as statements_bp

    register_core_routes(app)
    app.register_blueprint(demo_bp)
    app.register_blueprint(phase9_bp)
    app.register_blueprint(astra_bp)
    register_cache_invalidation()
    app.register_blueprint(astra_insights_bp)
    app.register_blueprint(receipts_bp)
    app.register_blueprint(statements_bp)
    app.register_blueprint(recurring_bp)

    # Finvora-branded page aliases (existing /astra routes remain fully supported).
    app.add_url_rule("/finvora", endpoint="finvora_page", view_func=astra_page, methods=["GET"])
    app.add_url_rule("/finvora/insights", endpoint="finvora_insights_page", view_func=insights_page, methods=["GET"])
