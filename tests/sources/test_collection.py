from custom_components.trakt_tv.sources.collection import fetch_collection

from ..fake_trakt import FakeTrakt, build_client, build_configuration, build_items


async def test_only_the_needed_pages_are_requested() -> None:
    trakt = FakeTrakt(
        {
            "sync/collection/movies": build_items("movie", 300),
            "sync/collection/shows": build_items("show", 5),
        }
    )
    configuration = build_configuration(
        {"collection": {"movie": {"max_medias": 200}, "show": {}}}
    )

    collection = await fetch_collection(build_client(trakt), configuration)

    assert sorted(trakt.urls) == [
        "sync/collection/movies?extended=full&page=1&limit=100",
        "sync/collection/movies?extended=full&page=2&limit=100",
        "sync/collection/shows?extended=full&page=1&limit=20",
    ]
    assert [media.ids.trakt for media in collection["movie"]] == list(range(1, 201))
    assert [media.ids.trakt for media in collection["show"]] == [1, 2, 3, 4, 5]


async def test_last_page_is_limited_to_the_missing_medias() -> None:
    first_page = build_items("movie", 100)
    trakt = FakeTrakt({"sync/collection/movies": first_page})
    configuration = build_configuration({"collection": {"movie": {"max_medias": 101}}})

    await fetch_collection(build_client(trakt), configuration)

    assert trakt.urls == [
        "sync/collection/movies?extended=full&page=1&limit=100",
        "sync/collection/movies?extended=full&page=2&limit=1",
    ]


async def test_empty_collection() -> None:
    trakt = FakeTrakt()
    configuration = build_configuration({"collection": {"movie": {}, "show": {}}})

    collection = await fetch_collection(build_client(trakt), configuration)

    assert collection == {"movie": [], "show": []}
    assert len(trakt.urls) == 2
