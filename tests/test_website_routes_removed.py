def test_public_website_tool_routes_are_not_registered():
    import app

    paths = app.app.openapi()["paths"]
    assert "/api/tools/youtube-transcript" not in paths
    assert "/api/tools/youtube-metadata" not in paths
