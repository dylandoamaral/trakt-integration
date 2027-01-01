from custom_components.trakt_tv.sources.recommendation import fetch_recommendation

from ..fake_trakt import FakeTrakt, build_client, build_configuration, build_media


async def test_recommendation() -> None:
    trakt = FakeTrakt({"recommendations/shows": [build_media(2), build_media(1)]})
    configuration = build_configuration({"recommendation": {"show": {"max_medias": 2}}})

    recommendation = await fetch_recommendation(build_client(trakt), configuration)

    assert [media.ids.trakt for media in recommendation["show"]] == [2, 1]
    assert trakt.urls == [
        "recommendations/shows?limit=2&ignore_collected=false&extended=full"
    ]
