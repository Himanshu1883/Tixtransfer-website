from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from cms.league_standings import configuration, public_payload, standings_page

class LeagueStandingsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        competition = request.query_params.get('competition', 'premier-league')
        if competition != 'premier-league':
            from cms.desktop_standings import COMPETITIONS, get_payload
            if competition not in COMPETITIONS:
                return Response({'detail': 'Unknown competition.'}, status=404)
            data = get_payload(competition, request.query_params.get('lang', 'en'))
            if competition == 'la-liga' and data.get('unavailable'):
                from cms.extra_standings import laliga_payload
                data = laliga_payload(request.query_params.get('lang', 'en'))
        elif competition == 'premier-league':
            page = standings_page()
            data = public_payload(page, configuration(page), request.query_params.get('lang', 'en'))
        else:
            return Response({'detail': 'Unknown competition.'}, status=404)
        response = Response({'data': data})
        response['Cache-Control'] = 'no-store'
        return response
