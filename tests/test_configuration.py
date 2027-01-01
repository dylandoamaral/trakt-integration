from zoneinfo import ZoneInfo

from custom_components.trakt_tv.configuration import Configuration

CONFIGURATION = Configuration(
    {
        "language": "fr",
        "timezone": "Europe/Paris",
        "sensors": {
            "upcoming": {"movie": {"days_to_fetch": 60}},
            "lists": [{"friendly_name": "My list", "list_id": "1"}],
            "stats": ["movies_plays"],
        },
    }
)


def test_configuration() -> None:
    assert CONFIGURATION.language == "fr"
    assert CONFIGURATION.timezone == ZoneInfo("Europe/Paris")


def test_source_exists() -> None:
    assert CONFIGURATION.source_exists("upcoming")
    assert not CONFIGURATION.source_exists("watchlist")


def test_get_options() -> None:
    assert CONFIGURATION.get_options("upcoming") == {"movie": {"days_to_fetch": 60}}
    assert CONFIGURATION.get_options("watchlist") == {}


def test_list_options_are_by_friendly_name() -> None:
    assert list(CONFIGURATION.get_options("lists")) == ["My list"]


def test_is_stat_enabled() -> None:
    assert CONFIGURATION.is_stat_enabled("movies_plays")
    assert not CONFIGURATION.is_stat_enabled("movies_watched")
    assert Configuration({"sensors": {"stats": ["all"]}}).is_stat_enabled("anything")


def test_empty_configuration() -> None:
    configuration = Configuration({})

    assert configuration.language == "en"
    assert configuration.timezone == ZoneInfo("UTC")
    assert not configuration.source_exists("upcoming")
    assert configuration.get_options("lists") == {}
    assert not configuration.is_stat_enabled("movies_plays")
