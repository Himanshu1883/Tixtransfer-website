from rest_framework.response import Response


def with_tournament_hub(request, page, build_response) -> Response:
    """Tournament page response with the structured hub (``data.hub``) when the page has one.

    The hub is live (fixtures, prices, standings), so the ETag is computed over page and hub
    together; a page-only ETag would answer 304 while the hub has moved on.

    Hub query: ``type`` (all|standard|hospitality), ``available`` (1|0), ``sort`` (date|price),
    ``club`` (club slug), ``month`` (YYYY-MM), ``max_price``, ``together`` (passed on to listings),
    ``page``, ``per_page``.
    """
    from cms.http import _with_cache_headers, localize_response_display
    from cms.site_images import rewrite_image_urls
    from cms.tournament_hub import has_hub, hub_payload

    if page is None or not has_hub(page):
        return build_response()
    if_none_match = request.META.pop('HTTP_IF_NONE_MATCH', None)
    try:
        response = build_response()
    finally:
        if if_none_match is not None:
            request.META['HTTP_IF_NONE_MATCH'] = if_none_match
    if response.status_code != 200 or not isinstance((response.data or {}).get('data'), dict):
        return response
    locale = getattr(request, 'locale', 'en')
    hub = rewrite_image_urls(hub_payload(page, locale=locale, query=request.query_params), request)
    data = {**response.data['data'], 'hub': localize_response_display(hub, locale)}
    return _with_cache_headers(Response({'data': data}), data, request)
