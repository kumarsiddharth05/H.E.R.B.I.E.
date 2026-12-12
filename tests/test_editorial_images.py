import httpx

from herbie import editorial_images


def test_commons_lookup_requires_a_supported_license_and_verified_hosts(monkeypatch):
    calls = []
    image = {
        "mime": "image/png",
        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Example.png",
        "thumburl": "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a1/Example.png",
        "extmetadata": {
            "Artist": {"value": "<b>Example creator</b>"},
            "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0/"},
            "LicenseShortName": {"value": "CC BY-SA 4.0"},
        },
    }

    def respond(request):
        calls.append(request)
        if request.url.host == "en.wikipedia.org":
            assert request.url.params["pilicense"] == "free"
            return httpx.Response(200, json={"query": {"pages": [{"pageimage": "Example.png"}]}})
        return httpx.Response(200, json={"query": {"pages": [{"imageinfo": [image]}]}})

    client_type = httpx.Client
    monkeypatch.setattr(
        editorial_images.httpx,
        "Client",
        lambda **kwargs: client_type(transport=httpx.MockTransport(respond), **kwargs),
    )
    editorial_images._lookup.cache_clear()
    result = editorial_images.article_image("Exact source", "Test")
    assert result and result.attribution == "Example creator"
    assert editorial_images.article_image("Exact source", "Test") == result
    assert len(calls) == 2
    image["thumburl"] = "https://untrusted.test/Example.png"
    assert editorial_images.article_image("Second source", "Test") is None
    editorial_images._lookup.cache_clear()
