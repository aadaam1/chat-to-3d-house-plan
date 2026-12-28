"""Hourly weather from an EPW file, and the sun's path at the site."""
import calendar
import math
import zipfile
from collections import namedtuple

import numpy as np

from .house import HouseError

Weather = namedtuple('Weather', 'place offset dates hour air global_h direct_n diffuse_h direct_lx diffuse_lx sun sky_C wind wind_from')


def sun_path(latitude, longitude, offset, hour):
    """Unit vectors to the sun, X east, Y north and Z up, for each hour of a 365-day year."""
    # Low-precision almanac formula, good to a few hundredths of a degree. 2025 stands in for every year.
    n = np.arange(8760) // 24 + (hour - offset) / 24 + 9131.5
    mean, orbit = 280.460 + .9856474 * n, np.radians(357.528 + .9856003 * n)
    path = np.radians(mean + 1.915 * np.sin(orbit) + .020 * np.sin(2 * orbit))
    lean = np.radians(23.439 - 4e-7 * n)
    right = np.arctan2(np.cos(lean) * np.sin(path), np.cos(path))
    tilt, lat = np.arcsin(np.sin(lean) * np.sin(path)), math.radians(latitude)
    sidereal = np.radians(280.46062 + 360.98564737 * n + longitude)
    angle = sidereal - right
    east = -np.cos(tilt) * np.sin(angle)
    north = np.cos(lat) * np.sin(tilt) - np.sin(lat) * np.cos(tilt) * np.cos(angle)
    up = np.sin(lat) * np.sin(tilt) + np.cos(lat) * np.cos(tilt) * np.cos(angle)
    return np.c_[east, north, up]


def weather_path(house):
    if not house.site['weather']:
        raise HouseError('site weather: name an EPW file to run a year. Free ones for most places are at climate.onebuilding.org')
    path = house.folder / house.site['weather']
    if not path.is_file():
        raise HouseError(f'site weather: {house.site["weather"]} was not found next to the house file')
    return path


def read(house):
    path = weather_path(house)
    if path.suffix.lower() == '.zip':
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.lower().endswith('.epw')), None)
            if not name:
                raise HouseError(f'{path.name}: no EPW file inside')
            text = z.read(name).decode('latin1')
    else:
        text = path.read_text(encoding='latin1')
    lines = text.splitlines()
    try:
        head = lines[0].split(',')
        offset = float(head[8])
        rows = np.array([[float(r[j]) for j in (1, 2, 3, 6, 13, 14, 15, 17, 18, 7, 12, 20, 21, 23)]
                         for r in (line.split(',') for line in lines[8:] if line.strip())]).T
    except (IndexError, ValueError):
        raise HouseError(f'{path.name}: not a readable EPW weather file') from None
    dates = np.array([(m, d, h) for m in range(1, 13) for d in range(1, 1 + calendar.monthrange(2025, m)[1]) for h in range(1, 25)])
    if rows.shape != (14, 8760) or not np.array_equal(dates, rows[:3].T):
        raise HouseError(f'{path.name}: expected 8,760 consecutive hours without a leap day')
    air, total, direct, diffuse, direct_lx, diffuse_lx, dew, infrared, wind_from, wind, cloud = rows[3:].copy()
    gap = total >= 9999
    total[gap] = 0
    if np.abs(air).max() > 70 or max(total.max(), direct.max(), diffuse.max()) > 1600 or rows[4:7].min() < 0:
        raise HouseError(f'{path.name}: temperature or solar values are missing')
    # Many files leave illuminance out. Typical luminous efficacies stand in, lm/W.
    direct_lx = np.where(direct_lx >= 999900, 105 * direct, direct_lx)
    diffuse_lx = np.where(diffuse_lx >= 999900, 120 * diffuse, diffuse_lx)
    # Longwave radiation from the sky, estimated from humidity and cloud where the file has none (Clark and Allen).
    dew, cloud = np.where(dew > 70, air - 8, dew), np.where(cloud > 10, 5, cloud)
    kelvin = air + 273.15
    guess = 5.67e-8 * kelvin ** 4 * (.787 + .764 * np.log((dew + 273.15) / 273)) * (1 + .0224 * cloud - .0035 * cloud ** 2 + .00028 * cloud ** 3)
    sky_C = (np.where((infrared <= 0) | (infrared >= 9999), guess, infrared) / 5.67e-8) ** .25 - 273.15
    wind, wind_from = np.where(wind >= 999, 0, wind), np.where(wind_from >= 999, 0, wind_from)
    hour = dates[:, 2] - .5
    sun = sun_path(house.site['latitude'], house.site['longitude'], offset, hour)
    direct[sun[:, 2] <= 0] = 0
    direct_lx[sun[:, 2] <= 0] = 0
    total = np.where(gap, diffuse + direct * np.maximum(0, sun[:, 2]), total)
    return Weather(', '.join(v.strip() for v in head[1:4] if v.strip(' -')), offset, dates, hour, air, total, direct, diffuse, direct_lx, diffuse_lx, sun, sky_C, wind, wind_from)
