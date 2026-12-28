"""Write an invented weather year in EPW form, so the example needs no download.

Seasons, day length and passing cloud are plausible, but this is no real place.
Use a measured file for a real house.
"""
import calendar
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from greenfield.weather import sun_path  # noqa: E402


def write(path, latitude, longitude, offset, elevation, mean, swing, seed=1):
    dice = np.random.default_rng(seed)
    hour = np.tile(np.arange(24) + .5, 365)
    day = np.repeat(np.arange(365), 24)
    up = np.maximum(0, sun_path(latitude, longitude, offset, hour)[:, 2])
    clear = 1098 * up * np.exp(-.057 / np.maximum(up, .02))
    cloud = np.zeros(365)
    for i in range(1, 365):
        cloud[i] = .65 * cloud[i - 1] + dice.normal(0, .5)
    share = np.clip(.62 - .22 * cloud, .18, 1)[day]
    total = clear * share
    k = np.clip(total / np.maximum(1, 1367 * up), 0, .8)
    part = np.where(k <= .22, 1 - .09 * k, np.where(k > .8, .165, .9511 - .1604 * k + 4.388 * k ** 2 - 16.638 * k ** 3 + 12.336 * k ** 4))
    diffuse = total * part
    direct = np.where(up > .03, (total - diffuse) / np.maximum(up, .03), 0).clip(0, 1000)
    season = -math.copysign(1, latitude) * np.cos(2 * np.pi * (day - 20) / 365)
    air = mean + swing * season + 5 * (share - .5) * np.sign(season) + 5 * share * np.cos(2 * np.pi * (hour - 15) / 24)
    head = [f'LOCATION,Invented place,-,-,synthetic,000000,{latitude},{longitude},{offset},{elevation}', 'DESIGN CONDITIONS,0', 'TYPICAL/EXTREME PERIODS,0', 'GROUND TEMPERATURES,0',
            'HOLIDAYS/DAYLIGHT SAVINGS,No,0,0,0', 'COMMENTS 1,Synthetic weather for the example house', 'COMMENTS 2,', 'DATA PERIODS,1,1,Data,Sunday,1/ 1,12/31']
    dates = [(m, d, h) for m in range(1, 13) for d in range(1, 1 + calendar.monthrange(2025, m)[1]) for h in range(1, 25)]
    rows = [f'2025,{m},{d},{h},0,-,{t:.1f},{t - 4:.1f},75,99000,0,0,300,{g:.0f},{n:.0f},{f:.0f},999999,999999,999999,9999,180,3,5,5,20,2000,9,999999999,15,.1,0,88,.2,0,0'
            for (m, d, h), t, g, n, f in zip(dates, air, total, direct, diffuse)]
    Path(path).write_text('\n'.join(head + rows) + '\n')


if __name__ == '__main__':
    write(Path(__file__).with_name('invented-weather.epw'), 44, -72, -5, 300, 7.5, 13)
