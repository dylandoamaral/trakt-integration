"""Statistics of the user."""

from typing import Any

from ..api.client import TraktClient


async def fetch_stats(client: TraktClient) -> dict[str, Any]:
    """Fetch the statistics, flattened such as movies_plays."""
    stats = {}
    for key, value in (await client.request("get", "users/me/stats")).items():
        if isinstance(value, dict):
            stats.update({f"{key}_{name}": stat for name, stat in value.items()})
        else:
            stats[key] = value

    return stats
