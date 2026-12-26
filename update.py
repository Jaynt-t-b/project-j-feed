"""Собирает публичные посты Boosty с нужным тегом в feed.json и публикует изменения на GitHub.

Работает без входа в Boosty: в файл попадает только то, что сайт показывает всем.
Запуск без публикации: python update.py --no-push
"""
import json, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

BLOG, TAG = 'azll3', 'project j'
HERE = Path(__file__).resolve().parent
FILE, LOG = HERE / 'feed.json', HERE / 'update.log'


def plain(s):
    return ' '.join(str(s or '').split())


def page(offset):
    query = {'limit': 50, **({'offset': offset} if offset else {})}
    url = f'https://api.boosty.to/v1/blog/{BLOG}/post/?{urlencode(query)}'
    for attempt in range(1, 4):
        try:
            with urlopen(Request(url, headers={'Accept': 'application/json', 'User-Agent': 'project-j-feed'}), timeout=20) as r:
                data = json.load(r)
            if not isinstance(data.get('data'), list):
                raise ValueError('Неожиданный формат ответа Boosty')
            return data
        except Exception:
            if attempt == 3:
                raise
            time.sleep(attempt * 3)


def text_of(blocks):
    out = ''
    for b in blocks:
        if b.get('type') not in ('text', 'link'):
            continue
        if b.get('modificator') == 'BLOCK_END':
            out += '\n'
            continue
        try:
            out += json.loads(b['content'])[0] or ''
        except (ValueError, KeyError, IndexError, TypeError):
            pass
    return '\n'.join(filter(None, map(plain, out.split('\n'))))[:600]


def picture(url):
    u = urlsplit(str(url or ''))
    known = u.hostname and (u.hostname == 'images.boosty.to' or u.hostname.endswith('.okcdn.ru'))
    return url if u.scheme == 'https' and known else ''


def media_of(blocks):
    found = []
    for b in blocks:
        if b.get('type') == 'image':
            found.append({'type': 'image', 'src': picture(b.get('url'))})
        elif b.get('type') == 'ok_video':
            found.append({'type': 'video', 'src': picture(b.get('preview') or b.get('defaultPreview')), 'seconds': b.get('duration') or 0})
    return [m for m in found if m['src']][:12]


def convert(p):
    blocks = p.get('data') or p.get('teaser') or []
    return {'id': p['id'], 'title': plain(p.get('title')), 'at': p['publishTime'], 'text': text_of(blocks),
            'locked': p.get('hasAccess') is False, 'media': media_of(blocks)}


def collect():
    found, offset = [], ''
    for _ in range(40):
        answer = page(offset)
        found += [p for p in answer['data'] if p.get('isPublished') and not p.get('isDeleted')
                  and any(plain(t.get('title')).lower() == TAG for t in p.get('tags') or [])]
        extra = answer.get('extra') or {}
        if extra.get('isLast') or not extra.get('offset') or extra['offset'] == offset:
            break
        offset = extra['offset']
    return [convert(p) for p in sorted(found, key=lambda p: -p['publishTime'])]


def git(*args):
    r = subprocess.run(['git', *args], cwd=HERE, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode:
        raise RuntimeError(f'git {args[0]}: {(r.stderr or r.stdout).strip()[-400:]}')
    return r.stdout.strip()


def main():
    posts = collect()
    try:
        old = json.loads(FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        old = {}
    if old.get('posts') != posts:
        feed = {'updated': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z'), 'blog': BLOG, 'tag': TAG, 'posts': posts}
        FILE.write_text(json.dumps(feed, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    if '--no-push' in sys.argv:
        return f'постов: {len(posts)}, без публикации'
    if git('status', '--porcelain', '--', 'feed.json'):
        git('add', 'feed.json')
        git('commit', '-m', 'Обновлена лента', '--', 'feed.json')
    # Отправляет и то, что не ушло в прошлый раз, например без интернета
    if git('rev-list', '--count', '@{u}..HEAD') != '0':
        git('push')
        return f'постов: {len(posts)}, лента опубликована'
    return f'постов: {len(posts)}, изменений нет'


if __name__ == '__main__':
    try:
        result, code = main(), 0
    except Exception as e:
        result, code = f'ошибка: {e}', 1
    line = f'{datetime.now():%Y-%m-%d %H:%M:%S}  {result}'
    if sys.stdout:
        print(line)
    try:
        kept = LOG.read_text(encoding='utf-8').splitlines()[-199:] if LOG.exists() else []
        LOG.write_text('\n'.join([*kept, line]) + '\n', encoding='utf-8')
    except OSError:
        pass
    sys.exit(code)
