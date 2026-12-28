"""Published minimum sizes for homes, by country, each with the text it was read in.

Building rules change, differ by town, and have exceptions that no table can hold. These are starting points for a first plan.
Anything a study relies on has to be checked with the local building office.
"""
READ = '2026-12-25'  # The day these texts were read.

# Every rule the model can compare with a house: label, unit, whether the figure is the least or the most, and a comfortable size.
# The comfortable sizes are this library's own rules of thumb and come from no standard.
RULES = {
    'ceiling_living': ('Ceiling height in living rooms and bedrooms', 'm', 'least', 2.6),
    'ceiling_attic': ('Ceiling height in rooms under a sloping roof', 'm', 'least', 2.4),
    'ceiling_other': ('Ceiling height in halls and bathrooms', 'm', 'least', 2.4),
    'slope_share': ('Share of the floor that needs this height under a slope', '%', 'least', None),
    'slope_ignore': ('Floor lower than this does not count', 'm', 'least', None),
    'room_area': ('Floor area of a living room or bedroom', 'm²', 'least', 10),
    'room_width': ('Width of a living room or bedroom', 'm', 'least', 2.7),
    'single_bedroom': ('Floor area of a bedroom for one', 'm²', 'least', 9),
    'double_bedroom': ('Floor area of a bedroom for two', 'm²', 'least', 13),
    'window_share': ('Window area as a share of the floor', '%', 'least', 15),
    'escape_area': ('Clear opening of a bedroom escape window', 'm²', 'least', None),
    'escape_width': ('Clear width of that window', 'm', 'least', None),
    'escape_height': ('Clear height of that window', 'm', 'least', None),
    'escape_sill': ('Height of its sill above the floor', 'm', 'most', None),
    'entrance_door': ('Clear width of the front door', 'm', 'least', .9),
    'hall_width': ('Width of halls', 'm', 'least', 1.1),
    'stair_width': ('Width of stairs', 'm', 'least', .9),
    'stair_rise': ('Height of one step', 'm', 'most', .18),
    'stair_going': ('Depth of one step', 'm', 'least', .27),
    'stair_pitch': ('Slope of stairs', '°', 'most', 36),
    'boundary': ('Distance from walls to the plot boundary', 'm', 'least', None),
    'boundary_windows': ('Distance from walls with windows or doors to the boundary', 'm', 'least', None),
    'boundary_blank': ('Distance from walls without openings to the boundary', 'm', 'least', None),
    'built_share': ('Share of the plot that is built on', '%', 'most', None),
    'top': ('Height of the roof above the ground', 'm', 'most', None),
    'u_wall': ('Heat lost through outside walls', 'W/m²K', 'most', None),
    'u_roof': ('Heat lost through the roof', 'W/m²K', 'most', None),
    'u_floor': ('Heat lost through the ground floor', 'W/m²K', 'most', None),
    'u_window': ('Heat lost through windows', 'W/m²K', 'most', None),
    'u_door': ('Heat lost through outside doors', 'W/m²K', 'most', None),
}


def rule(value, source, section, notes='', kind='law'):
    return dict(value=value, kind=kind, section=section, notes=notes, source=source)


def law(name, url, date):
    return dict(name=name, url=url, date=date)


CZ = law('Decree 146/2024 Sb. on construction requirements, text valid from July 2026', 'https://www.zakonyprolidi.cz/cs/2024-146', '2026-07-01')
AT = law('OIB-Richtlinie 3, 2019', 'https://www.tirol.gv.at/fileadmin/themen/bauen-wohnen/baupolizei/downloads/OIB-RL_3/Ausgabe_2019/Richtlinie_3_12.04.19.pdf', '2019-04-12')
BY = law('Bavarian building code, BayBO', 'https://www.gesetze-bayern.de/Content/Document/BayBO-45', '2026-05-01')
SN = law('Saxon building code, SächsBO', 'https://www.haufe.de/id/norm/bauordnung-sachsen-47-aufenthaltsraeume-HI1247632_p47.html', '2022-06-08')
PL = law('Polish technical conditions for buildings, Dz.U. 2019 poz. 1065', 'https://eli.gov.pl/api/acts/DU/2019/1065/text.html', '2019')
EN = law('Nationally described space standard, England', 'https://www.gov.uk/government/publications/technical-housing-standards-nationally-described-space-standard', '2016-05-19')
ADK = law('Approved Document K, England, 2013 edition', 'https://www.gov.uk/government/publications/protection-from-falling-collision-and-impact-approved-document-k', '2013-04-06')
FR = law('Décret 2002-120 on decent housing, France', 'https://www.sites-cites.fr/app/uploads/2022/01/decret-logement-decent.pdf', '2023-01-01')
OH = law('Residential Code of Ohio, chapter 3, based on the US model code', 'https://www.law.cornell.edu/regulations/ohio/Ohio-Admin-Code-4101-8-3-01', '')
MN = law('Minnesota Rules 1309.0305, based on the US model code', 'https://www.revisor.mn.gov/rules/1309.0305/', '')
BC = law('Boulder County handout B32, on the 2021 model code', 'https://bouldercounty.gov/property-and-land/land-use/building/building-publications/residential-stairways-handrails-ramps-and-guards-b32/', '')
OWN = law("This library's own starting point, near the middle of the national rules it knows", '', '')
SUMMARY = 'Read only in a summary of the text. Check it.'
PLAN = 'Applies where the local plan has adopted it.'

SETS = {
    'europe': dict(name='Europe, common starting values', units='metric', note='There is no single European minimum. Countries, and often regions, set their own, so look for the rules of your country next.', rules={
        'ceiling_living': rule(2.5, OWN, '', 'Known national minimums run from none in England and Wales to 2.70 m in Italy and Portugal.', 'rule of thumb'),
        'ceiling_attic': rule(2.2, OWN, '', '', 'rule of thumb'), 'ceiling_other': rule(2.1, OWN, '', '', 'rule of thumb'),
        'slope_share': rule(50, OWN, '', '', 'rule of thumb'), 'slope_ignore': rule(1.5, OWN, '', '', 'rule of thumb'),
        'room_area': rule(8, OWN, '', '', 'rule of thumb'), 'window_share': rule(12.5, OWN, '', '', 'rule of thumb'),
        'entrance_door': rule(.8, OWN, '', '', 'rule of thumb'), 'stair_width': rule(.8, OWN, '', '', 'rule of thumb'),
        'stair_rise': rule(.19, OWN, '', '', 'rule of thumb'), 'stair_going': rule(.23, OWN, '', '', 'rule of thumb')}),
    'cz': dict(name='Czechia', units='metric', note='Protected areas, the zoning plan and fire safety can ask for more.', rules={
        'ceiling_living': rule(2.5, CZ, '§ 38', 'It may drop to 2.2 m over at most half of the floor.'), 'ceiling_attic': rule(2.2, CZ, '§ 38'),
        'slope_share': rule(50, CZ, '§ 38'), 'slope_ignore': rule(1.2, CZ, '§ 38'), 'room_area': rule(8, CZ, 'definition of living space'),
        'window_share': rule(10, CZ, '§ 20', 'Structural opening. Shade from neighbours is judged separately.'), 'entrance_door': rule(.8, CZ, '§ 39'),
        'boundary': rule(2, CZ, '§ 11', 'With exceptions for low buildings, local custom and public land.')}),
    'at': dict(name='Austria', units='metric', note='A newer edition from 2023 exists, and each state decides what it adopts.', rules={
        'ceiling_living': rule(2.4, AT, '11.2.3', 'For buildings with up to three homes. Others need 2.50 m.'), 'ceiling_attic': rule(2.4, AT, '11.2.4'), 'ceiling_other': rule(2.1, AT, '11.3.1'),
        'slope_share': rule(50, AT, '11.2.4'), 'slope_ignore': rule(1.5, AT, '11.2.4'), 'window_share': rule(12, AT, '9.1', 'Clear glass. More for rooms deeper than 5 m or under deep overhangs.')}),
    'de-by': dict(name='Germany, Bavaria', units='metric', note='Each German state has its own building code.', rules={
        'ceiling_living': rule(2.4, BY, 'Art. 45', 'It does not bind homes in building classes 1 and 2, which most detached houses are.', 'guidance'), 'ceiling_attic': rule(2.2, BY, 'Art. 45', 'As above.', 'guidance'),
        'slope_share': rule(50, BY, 'Art. 45'), 'slope_ignore': rule(1.5, BY, 'Art. 45'), 'window_share': rule(12.5, BY, 'Art. 45', 'Structural opening, one eighth of the floor.')}),
    'de-sn': dict(name='Germany, Saxony', units='metric', note='Each German state has its own building code.', rules={
        'ceiling_living': rule(2.4, SN, '§ 47'), 'ceiling_attic': rule(2.3, SN, '§ 47'), 'slope_share': rule(50, SN, '§ 47'), 'slope_ignore': rule(1.5, SN, '§ 47'),
        'window_share': rule(12.5, SN, '§ 47', 'Structural opening, one eighth of the floor.')}),
    'pl': dict(name='Poland', units='metric', note='A new regulation is being prepared, so look for the current text.', rules={
        'ceiling_living': rule(2.5, PL, '§ 72', SUMMARY), 'ceiling_attic': rule(2.2, PL, '§ 72', SUMMARY), 'slope_ignore': rule(1.9, PL, '§ 72', SUMMARY), 'window_share': rule(12.5, PL, '§ 57', SUMMARY),
        'stair_width': rule(.8, PL, '§ 68', SUMMARY), 'stair_rise': rule(.19, PL, '§ 68', SUMMARY),
        'boundary_windows': rule(4, PL, '§ 12'), 'boundary_blank': rule(3, PL, '§ 12', 'Less is allowed on narrow plots or by the local plan.')}),
    'england': dict(name='England', units='metric', note='Wales, Scotland and Northern Ireland have their own rules.', rules={
        'ceiling_living': rule(2.3, EN, '10(i)', PLAN, 'guidance'), 'slope_share': rule(75, EN, '10(i)', 'Of the whole floor area.', 'guidance'), 'slope_ignore': rule(1.5, EN, '10(f)', '', 'guidance'),
        'single_bedroom': rule(7.5, EN, '10(c)', PLAN, 'guidance'), 'double_bedroom': rule(11.5, EN, '10(d)', PLAN, 'guidance'), 'room_width': rule(2.15, EN, '10(c)', 'Bedrooms only. One double needs 2.75 m and others 2.55 m.', 'guidance'),
        'stair_rise': rule(.22, ADK, 'Table 1.1', '', 'guidance'), 'stair_going': rule(.22, ADK, 'Table 1.1', '', 'guidance'), 'stair_pitch': rule(42, ADK, 'Table 1.1', '', 'guidance')}),
    'france': dict(name='France', units='metric', note='This decree sets what a rented home must have. Building rules ask for more.', rules={
        'ceiling_living': rule(2.2, FR, 'Article 4', 'For the main room. A volume of 20 m³ is the other way to meet it.'), 'room_area': rule(9, FR, 'Article 4', 'For the main room.')}),
    'us': dict(name='United States, model residential code', units='us', note='States and cities adopt the model code in different years and change it. These figures come from state texts, so check your own.', rules={
        'ceiling_living': rule(2.134, OH, '305.1'), 'ceiling_other': rule(2.032, OH, '305.1', 'Bathrooms and laundries. Halls need 7 ft.'), 'ceiling_attic': rule(2.134, MN, 'R305.1'), 'slope_share': rule(50, MN, 'R305.1'), 'slope_ignore': rule(1.524, MN, 'R305.1'),
        'room_area': rule(6.5, OH, '304.1', 'Kitchens are exempt.'), 'room_width': rule(2.134, OH, '304.2', 'Kitchens are exempt.'), 'window_share': rule(8, OH, '303.1', 'Glass area. Half as much has to open.'),
        'escape_area': rule(.53, OH, '310.2.1', '0.465 m² is enough at ground level.'), 'escape_width': rule(.508, OH, '310.2.1'), 'escape_height': rule(.61, OH, '310.2.1'), 'escape_sill': rule(1.118, OH, '310.2.2'),
        'entrance_door': rule(.813, OH, '311.2'), 'hall_width': rule(.914, OH, '311.6'), 'stair_width': rule(.914, OH, '311.7.1'),
        'stair_rise': rule(.197, BC, 'R311.7.5', 'Ohio allows 0.209 m.'), 'stair_going': rule(.254, BC, 'R311.7.5', 'Ohio allows 0.229 m.')}),
}

# Words that lead from a country or region to a set, and the money used there.
PLACES = [('de-by', ('bavaria', 'bayern')), ('de-sn', ('saxony', 'sachsen')), ('cz', ('czechia', 'czech republic', 'česko', 'cz')), ('at', ('austria', 'österreich', 'at')), ('pl', ('poland', 'polska', 'pl')),
          ('england', ('england',)), ('france', ('france', 'fr')), ('us', ('united states', 'usa', 'us', 'america'))]
EUROPE = ('albania andorra austria belgium bosnia bulgaria croatia cyprus czechia denmark england estonia finland france germany greece hungary iceland ireland italy kosovo latvia liechtenstein lithuania luxembourg malta moldova '
          'monaco montenegro netherlands norway poland portugal romania scotland serbia slovakia slovenia spain sweden switzerland ukraine wales').split() + ['united kingdom', 'uk', 'great britain', 'northern ireland', 'north macedonia', 'deutschland', 'italia', 'españa']
MONEY = {'CZK': ('czechia', 'czech republic', 'česko'), 'PLN': ('poland', 'polska'), 'GBP': ('england', 'scotland', 'wales', 'northern ireland', 'united kingdom', 'uk', 'great britain'), 'USD': ('united states', 'usa', 'us', 'america'), 'CHF': ('switzerland', 'liechtenstein'),
         'HUF': ('hungary',), 'SEK': ('sweden',), 'NOK': ('norway',), 'DKK': ('denmark',), 'ISK': ('iceland',), 'RON': ('romania',), 'CAD': ('canada',), 'AUD': ('australia',), 'NZD': ('new zealand',),
         'EUR': ('austria', 'belgium', 'bulgaria', 'croatia', 'cyprus', 'estonia', 'finland', 'france', 'germany', 'deutschland', 'greece', 'ireland', 'italy', 'italia', 'latvia', 'lithuania', 'luxembourg', 'malta', 'netherlands', 'portugal', 'slovakia', 'slovenia', 'spain', 'españa')}


def find(country, region=''):
    """The closest set for a place, or None when there is none to start from."""
    words = [w.strip().casefold() for w in (region, country) if w and w.strip()]
    for key, names in PLACES:
        if any(w in names for w in words):
            return key
    return 'europe' if any(w in EUROPE for w in words) else None


def money(country):
    return next((code for code, names in MONEY.items() if (country or '').strip().casefold() in names), None)
