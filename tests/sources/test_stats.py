from custom_components.trakt_tv.sources.stats import fetch_stats

from ..fake_trakt import FakeTrakt, build_client


async def test_stats_are_flattened() -> None:
    answer = {
        "movies": {"plays": 5},
        "ratings": {"total": 3, "distribution": {"1": 3}},
    }

    stats = await fetch_stats(build_client(FakeTrakt({"users/me/stats": answer})))

    assert stats == {
        "movies_plays": 5,
        "ratings_total": 3,
        "ratings_distribution": {"1": 3},
    }
