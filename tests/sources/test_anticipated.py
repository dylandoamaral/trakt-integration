from custom_components.trakt_tv.sources.anticipated import fetch_anticipated

from ..fake_trakt import FakeTrakt, build_client, build_configuration, build_items


async def test_anticipated() -> None:
    trakt = FakeTrakt({"movies/anticipated": build_items("movie", 2)})
    configuration = build_configuration(
        {"anticipated": {"movie": {"exclude_collected": True}}}
    )

    anticipated = await fetch_anticipated(build_client(trakt), configuration)

    assert [media.ids.trakt for media in anticipated["movie"]] == [1, 2]
    assert trakt.urls == [
        "movies/anticipated?limit=3&ignore_collected=True&extended=full"
    ]
