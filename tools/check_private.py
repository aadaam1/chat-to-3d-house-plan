"""Look for private details in everything git would publish. Run it before every push: python3 tools/check_private.py

Put your own words, one a line, in a file named .private-words next to this repository's README, or name one with --words.
That file is ignored by git. Findings are shown by file and line, and private words are never printed.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    'an email address': re.compile(r'[\w.+-]+@(?!example\.)[\w-]+\.[a-z]{2,}', re.I),
    'a home folder': re.compile(r'(?:/Users/|/home/|C:\\Users\\)(?!runner\b|you\b)[\w.-]+'),
    'a key or token': re.compile(r'(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|sk_[a-f0-9]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY)'),
    'an exact position': re.compile(r'(?:lat(?:itude)?|lon(?:gitude)?)["\']?\s*[:=]\s*-?\d{1,3}\.\d{3,}', re.I)}
MADE = {'.jpg', '.jpeg', '.png', '.pdf', '.gif', '.webp'}


def files():
    got = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '-co', '--exclude-standard', '-z'], capture_output=True, text=True, encoding='utf-8')
    top = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', '--show-toplevel'], capture_output=True, text=True)
    if got.returncode == 0 and Path(top.stdout.strip()).resolve() == ROOT:
        # A link to a folder is not a file to read. What it points at is in the list by itself.
        return [ROOT / f for f in got.stdout.split('\0') if f and (ROOT / f).is_file()]
    # Not a repository yet. Leave out what .gitignore names.
    return [p for p in ROOT.rglob('*') if p.is_file() and not any(q in ('.git', '__pycache__', '.DS_Store', '.private-words') or q.endswith(('results', 'to share')) for q in p.relative_to(ROOT).parts)]


def main():
    p = argparse.ArgumentParser(description='Look for private details before publishing.')
    p.add_argument('--words', type=Path, default=ROOT / '.private-words')
    args = p.parse_args()
    words = [w.strip() for w in args.words.read_text(encoding='utf-8').splitlines() if w.strip() and not w.startswith('#')] if args.words.exists() else []
    find = [re.compile(r'(?<!\w)' + re.escape(w) + r'(?!\w)', re.I) for w in words]
    bad = count = 0
    for f in files():
        count += 1
        name = f.relative_to(ROOT)
        raw = f.read_bytes()
        said = [(0, 'a private word in its name')] if any(q.search(str(name)) for q in find) else []
        if f.suffix.lower() in MADE:
            # Text in pictures cannot be read here, only what cameras and programs add to the file.
            if b'GPSLatitude' in raw or b'/Users/' in raw or b'/home/' in raw or any(q.search(raw.decode('latin-1')) or q.search(raw.decode('utf-8', 'ignore')) for q in find):
                said.append((0, 'details stored inside the picture or PDF'))
        else:
            for i, line in enumerate(raw.decode('utf-8', 'replace').splitlines(), 1):
                said += [(i, what) for what, q in PATTERNS.items() if q.search(line)]
                said += [(i, 'a private word') for q in find if q.search(line)]
            if f.suffix == '.json' and '"site"' in raw.decode('utf-8', 'replace'):
                site = json.loads(raw).get('site', {})
                said += [(0, f'{k} is more exact than a tenth of a degree') for k in ('latitude', 'longitude') if round(site.get(k, 0), 1) != site.get(k, 0)]
        for i, what in dict.fromkeys(said):
            bad += 1
            print(f'{name}{f":{i}" if i else ""}: {what}')
    print(f'{count} files checked against {len(words)} private words. ' + (f'{bad} to look at.' if bad else 'Nothing private found.'))
    if not words:
        print('No private words were given, so names and places were not looked for.')
    print('Look at every picture and PDF yourself.')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
