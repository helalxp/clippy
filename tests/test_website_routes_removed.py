def test_public_website_tool_routes_are_not_registered():
    import app

    paths = app.app.openapi()["paths"]
    assert "/api/tools/youtube-transcript" not in paths
    assert "/api/tools/youtube-metadata" not in paths


def test_retired_social_routes_are_absent():
    import app

    paths = app.app.openapi()["paths"]
    assert "/api/social/analytics" not in paths
    assert "/api/social/analytics/posts" not in paths
    assert "/api/social/analytics/impressions" not in paths
    assert "/api/social/post" not in paths
    assert "/api/social/user" not in paths
    assert "/api/social/scheduled" not in paths
    assert "/api/social/scheduled/{job_id}" not in paths
