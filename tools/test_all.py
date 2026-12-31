"""Every test, several at a time: python3 tools/test_all.py

Each group of tests runs in a process of its own, so a slow one does not hold up the others. Add names to run only those: around handover
"""
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(name):
    began = time.monotonic()
    done = subprocess.run([sys.executable, '-X', 'faulthandler', '-m', 'unittest', name], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', env=os.environ | {'PYTHONIOENCODING': 'utf-8'})
    return name, done, time.monotonic() - began


def main():
    for out in (sys.stdout, sys.stderr):
        out.reconfigure(encoding='utf-8', errors='replace')
    groups = [f'tests.{p.stem}.{c}' for p in sorted((ROOT / 'tests').glob('test_*.py')) for c in re.findall(r'^class (\w+)\(.*TestCase\)', p.read_text(encoding='utf-8'), re.M)]
    groups = [g for g in groups if not sys.argv[1:] or any(w in g for w in sys.argv[1:])]
    count = skipped = 0
    wrong = []
    with ThreadPoolExecutor(max(2, min(6, (os.cpu_count() or 2) - 1))) as pool:
        for name, done, took in pool.map(run, groups):
            said = re.search(r'^Ran (\d+) test', done.stderr, re.M)
            count += int(said[1]) if said else 0
            skipped += int((re.search(r'skipped=(\d+)', done.stderr) or [0, 0])[1])
            print(f'{"ok  " if not done.returncode else "FAIL"} {name} {took:.0f} s', flush=True)
            if done.returncode:
                wrong.append(name)
                print(done.stderr[-6000:] if said else f'It stopped with code {done.returncode} before the end\n{done.stderr[:6000]}', flush=True)
    print(f'{count} tests, {skipped} skipped, {len(wrong)} groups with mistakes')
    return bool(wrong) or not count


if __name__ == '__main__':
    sys.exit(main())
