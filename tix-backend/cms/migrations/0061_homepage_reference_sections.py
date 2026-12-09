"""Configure the supplied homepage design; all event records and counts remain catalogue-backed."""
from django.db import migrations

ORDER=['trust-strip','teams','popular-competitions','featured-events','big-events','categories','stats','trending-teams','hospitality','sell-tickets','how-to-buy','reviews','why-us','guides','seo-content','faq','newsletter']
COPY={
 'teams':('Browse by Football Team','Your Club','تصفح حسب فريق كرة القدم','ناديك'),
 'featured-events':('Upcoming Football Matches & Events','On Sale Now','المباريات والفعاليات القادمة','متاحة الآن'),
 'categories':('Concerts, F1 and Live Events','Beyond Football','الحفلات والفورمولا 1 والفعاليات الحية','أكثر من كرة القدم'),
 'trending-teams':('Trending Football Tickets','','تذاكر كرة القدم الرائجة',''),
 'big-events':('Big Events Coming Up','Don’t Miss','أبرز الفعاليات القادمة','لا تفوّت'),
 'why-us':('Why Fans Choose 1BoxOffice for Football Tickets','Our benefits','لماذا يختار المشجعون 1BoxOffice لتذاكر كرة القدم','مزايانا'),
 'faq':('Frequently Asked Questions','Quick Answers','الأسئلة الشائعة','إجابات سريعة'),
 'newsletter':('Subscribe & Score Exclusive Football Ticket Deals!','','اشترك واحصل على عروض حصرية لتذاكر كرة القدم!',''),
}
FAQ=[
 ('Is 1BoxOffice safe to buy from?','1BoxOffice has operated as a resale marketplace since 2006. Read the listing details and buyer guarantee before purchasing.','هل الشراء من 1BoxOffice آمن؟','يعمل 1BoxOffice كسوق لإعادة بيع التذاكر منذ عام 2006. اقرأ تفاصيل العرض وضمان المشتري قبل الشراء.'),
 ('What does the 150% guarantee cover?','See our buyer guarantee and terms for the protection available with your order.','ماذا يغطي ضمان 150٪؟','راجع ضمان المشتري والشروط لمعرفة الحماية المتاحة لطلبك.'),
 ('Why can prices differ from face value?','Independent sellers set their own prices, which can be above or below face value.','لماذا تختلف الأسعار عن القيمة الاسمية؟','يحدد البائعون المستقلون أسعارهم، وقد تكون أعلى أو أقل من القيمة الاسمية.'),
 ('How are tickets delivered?','Check the delivery method and instructions shown in each listing before you pay.','كيف يتم تسليم التذاكر؟','تحقق من طريقة التسليم والتعليمات الموضحة في كل عرض قبل الدفع.'),
 ('Do I need a club membership to buy?','Check the listing requirements before purchasing. Club membership rules apply to the club’s own sales channels.','هل أحتاج إلى عضوية في النادي للشراء؟','تحقق من متطلبات العرض قبل الشراء. تنطبق قواعد عضوية النادي على قنوات البيع الخاصة بالنادي.'),
]


def configure(apps,schema_editor):
    Page=apps.get_model('cms','SitePage');Section=apps.get_model('cms','PageSection');Item=apps.get_model('cms','SectionItem');Category=apps.get_model('api','Category');Tournament=apps.get_model('api','Tournament')
    alias=schema_editor.connection.alias
    categories=[]
    for name in ['Concerts','Formula 1','Festivals','Rugby','Tennis','Comedy','Boxing','UFC']:
        row=Category.objects.using(alias).filter(name__in={'Concerts':['Concerts','Concert'],'Comedy':['Comedy','Stand Up Comedy']}.get(name,[name])).first()
        if row:categories.append(str(row.pk))
    leagues=[]
    for aliases in [('Premier League','English Premier League'),('La Liga','LaLiga')]:
        row=Tournament.objects.using(alias).filter(tournament_name__in=aliases).first()
        if row:leagues.append(str(row.pk))
    for page in Page.objects.using(alias).filter(page_type='homepage'):
        page.extra={**(page.extra or {}),'section_order':ORDER,'layout_order_mode':'reference'};page.save(using=alias,update_fields=['extra'])
        for i,key in enumerate(ORDER):
            section,created=Section.objects.using(alias).get_or_create(page_id=page.pk,key=key)
            section.sort_order=i*10
            section.is_visible=True
            extra=dict(section.extra or {})
            if key in COPY:
                heading,kicker,ar_heading,ar_kicker=COPY[key];section.heading=heading;section.subheading=kicker
                extra['i18n']={**extra.get('i18n',{}),'ar':{**extra.get('i18n',{}).get('ar',{}),'heading':ar_heading,'subheading':ar_kicker}}
            if key=='teams':extra.update(preferred_teams=['Arsenal','Liverpool','Manchester United','Manchester City','Chelsea','Tottenham Hotspur','Real Madrid','Barcelona'],display_limit=8,limit=8)
            if key=='categories':
                descriptions=['Stadium tours and arena shows','Race weekends worldwide','Day and weekend passes','Internationals and club rugby','Tournaments and tour events','Stand-up tours and specials','Title fights and arena cards','Numbered cards and Fight Nights']
                cards=[]
                for name,description in zip(['Concerts','Formula 1','Festivals','Rugby','Tennis','Comedy','Boxing','UFC'],descriptions):
                    row=Category.objects.using(alias).filter(name__in={'Concerts':['Concerts','Concert'],'Comedy':['Comedy','Stand Up Comedy']}.get(name,[name])).first()
                    cards.append({'title':name,'description':description,'category_id':str(row.pk) if row else '', 'query':{'Festivals':'festival'}.get(name,name),'icon_index':len(cards)})
                extra.update(source='catalog',category_ids=categories,category_cards=cards)
                section.cta_label='All live events';section.cta_href='/events'
                extra['i18n']['ar'].update(cta_label='جميع الفعاليات الحية')
            if key=='stats':extra['show_ticket_total']=True
            if key=='trending-teams':extra.update(source='catalog',tournament_ids=leagues)
            if key=='faq':
                extra['source']='cms'
                if not Item.objects.using(alias).filter(section_id=section.pk).exists():
                    for index,(title,body,ar_title,ar_body) in enumerate(FAQ):
                        Item.objects.using(alias).create(section_id=section.pk,slug=f'faq-{index+1}',title=title,body=body,sort_order=index,extra={'i18n':{'ar':{'title':ar_title,'body':ar_body}}})
            if key=='hospitality' and not Item.objects.using(alias).filter(section_id=section.pk).exists():
                for index,(title,ar_title) in enumerate([('Football lounges with dining and padded seats','صالات كرة القدم مع تناول الطعام والمقاعد المبطنة'),('F1 grandstand and paddock packages','باقات مدرجات الفورمولا 1 والبادوك'),('Premium concert seats and boxes','مقاعد ومقصورات مميزة للحفلات')]):
                    Item.objects.using(alias).create(section_id=section.pk,slug=f'benefit-{index}',title=title,sort_order=index,extra={'i18n':{'ar':{'title':ar_title}}})
            section.extra=extra;section.save(using=alias)
        hero=Section.objects.using(alias).filter(page_id=page.pk,key='hero').first()
        if hero:
            extra=dict(hero.extra or {});extra.update(chip_source='categories',category_ids=categories,availability_label='Explore {count} upcoming events')
            extra['i18n']={**extra.get('i18n',{}),'ar':{**extra.get('i18n',{}).get('ar',{}),'availability_label':'استكشف {count} فعالية قادمة'}}
            hero.extra=extra;hero.save(using=alias,update_fields=['extra'])

class Migration(migrations.Migration):
    dependencies=[('cms','0060_team_market_panels')]
    operations=[migrations.RunPython(configure,migrations.RunPython.noop)]
