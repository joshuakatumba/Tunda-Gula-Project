from django.core.cache import cache


def clear_cached_pages():
    """Drop cached responses only. Clearing everything would also throw away paid-for translations."""
    if hasattr(cache, "delete_pattern"):  # Redis only; the tests use memory
        cache.delete_pattern("views.decorators.cache*")
    cache.delete("public:impact-stats")
