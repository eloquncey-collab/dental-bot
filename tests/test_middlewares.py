from bot.middlewares.rate_limit import RateLimitMiddleware


def test_rate_limit_middleware_created():
    middleware = RateLimitMiddleware(limit=10)
    assert middleware.limit == 10
