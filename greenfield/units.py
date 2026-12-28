"""Feet and inches for readers who think in them. All working is in metres."""
import re

FOOT, SQUARE = .3048, .09290304
ONE = re.compile(r'(?<![\w.,/])([+−-]?\d+(?:\.\d+)?)(?: to (\d+(?:\.\d+)?))? m(?![\w²³/])')
AREA = re.compile(r'(?<![\w.,/])(\d[\d,]*(?:\.\d+)?)(?: to (\d[\d,]*(?:\.\d+)?))? m²')


def feet(m):
    """3.25 as 10′ 8″, to the nearest inch. Under a foot, to a quarter of an inch."""
    inches = round(abs(m) / FOOT * 12)
    if abs(m) < FOOT * 23 / 24:
        n = round(abs(m) / FOOT * 48)
        return f'{"−" if m < 0 and n else ""}{n // 4 or ("" if n % 4 else 0)}{["", "¼", "½", "¾"][n % 4]}″'
    sign = '−' if m < 0 and inches else ''
    return f'{sign}{inches // 12}′ {inches % 12}″' if inches >= 12 else f'{sign}{inches}″'


def square(m2):
    v = m2 / SQUARE
    return f'{v:,.0f}' if v >= 10 else f'{v:.1f}'


# What a US reader expects in place of air, water and rain in metres. Room volumes are in cubic feet, stored water in gallons.
OTHER = {'m³/h': ('cfm', .5885777, 0), 'm³': ('cu ft', 35.314667, 0), 'mm': ('in', 1 / 25.4, 1), 'W/m²': ('W/sq ft', SQUARE, 1), 'kWh/m²': ('kWh/sq ft', SQUARE, 1), 'W/m²K': ('BTU/h ft² °F', .17611, 3), 'm²/m³': ('sq ft/cu ft', FOOT, 2), 'water': ('gal', 264.172, -1)}


def other(value, unit, us, digits=0):
    """A value and its unit as the reader wants them, with the decimals to show. Water is in m³ or gallons."""
    if us and unit in OTHER:
        name, k, digits = OTHER[unit]
        return value * k, name, digits
    return value, 'm³' if unit == 'water' else unit, digits


def words(text):
    """The same text with its lengths and areas in feet."""
    def length(m):
        a, b = m.groups()
        out = feet(float(a.replace('−', '-').replace('+', '')))
        return ('+' if a[0] == '+' else '') + out + (f' to {feet(float(b))}' if b else '')

    def area(m):
        a, b = (v and square(float(v.replace(',', ''))) for v in m.groups())
        return f'{a} to {b} sq ft' if b else f'{a} sq ft'
    # A share of one area in another is the same number in any unit.
    text = re.sub(r'm² of outer surface for each m² of floor', 'sq ft of outer surface for each sq ft of floor', text)
    return ONE.sub(length, AREA.sub(area, text))
