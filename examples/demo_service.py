"""Demo service to test PR Sentinel live automated review."""

def calculate_discount(price: float, rate: float) -> float:
    """Clean function: calculates discount safely."""
    if price < 0 or rate < 0:
        return 0.0
    return price * (1.0 - rate)


def get_user_display_name(users_cache: dict, user_id: str) -> str:
    """Fatal bug: dict.get() returns None on miss, directly causing TypeError on dereference."""
    user = users_cache.get(user_id)
    return user.name.strip()
