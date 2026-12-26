// Собирает публичные посты Boosty с нужным тегом в feed.json для сайта.
// Работает без входа в аккаунт: в файл попадает только то, что Boosty показывает всем.
import {readFile, writeFile} from 'node:fs/promises';

const BLOG = 'azll3';
const TAG = 'project j';
const FILE = new URL('./feed.json', import.meta.url);
const HEARTBEAT = 30 * 864e5; // GitHub выключает расписание после 60 дней тишины в репозитории

const plain = s => String(s ?? '').replace(/\s+/g, ' ').trim();
const same = (a, b) => plain(a).toLowerCase() === plain(b).toLowerCase();

async function page(offset) {
  const url = new URL(`https://api.boosty.to/v1/blog/${BLOG}/post/`);
  url.searchParams.set('limit', '50');
  if (offset) url.searchParams.set('offset', offset);
  for (let attempt = 1; ; attempt++) {
    try {
      const r = await fetch(url, {headers: {Accept: 'application/json'}, signal: AbortSignal.timeout(20000)});
      if (!r.ok) throw Error('Boosty ответил ' + r.status);
      const json = await r.json();
      if (!Array.isArray(json.data)) throw Error('Неожиданный формат ответа Boosty');
      return json;
    } catch (e) {
      if (attempt === 3) throw e;
      await new Promise(done => setTimeout(done, attempt * 3000));
    }
  }
}

function textOf(blocks) {
  let out = '';
  for (const b of blocks) {
    if (b.type !== 'text' && b.type !== 'link') continue;
    if (b.modificator === 'BLOCK_END') {out += '\n'; continue}
    try {out += JSON.parse(b.content)[0] ?? ''} catch { }
  }
  return out.split('\n').map(plain).filter(Boolean).join('\n').slice(0, 600);
}

function picture(url) {
  try {
    const u = new URL(url);
    const known = u.hostname === 'images.boosty.to' || u.hostname.endsWith('.okcdn.ru');
    return u.protocol === 'https:' && known ? u.href : '';
  } catch {return ''}
}

function mediaOf(blocks) {
  return blocks.flatMap(b => {
    if (b.type === 'image') return [{type: 'image', src: picture(b.url)}];
    if (b.type === 'ok_video') return [{type: 'video', src: picture(b.preview || b.defaultPreview), seconds: b.duration || 0}];
    return [];
  }).filter(m => m.src).slice(0, 12);
}

function convert(p) {
  const blocks = p.data?.length ? p.data : p.teaser || [];
  return {id: p.id, title: plain(p.title), at: p.publishTime, text: textOf(blocks), locked: p.hasAccess === false, media: mediaOf(blocks)};
}

const found = [];
for (let offset = '', n = 0; n < 40; n++) {
  const {data, extra} = await page(offset);
  found.push(...data.filter(p => p.isPublished && !p.isDeleted && p.tags?.some(t => same(t.title, TAG))));
  if (extra?.isLast || !extra?.offset || extra.offset === offset) break;
  offset = extra.offset;
}
const posts = found.sort((a, b) => b.publishTime - a.publishTime).map(convert);

const old = await readFile(FILE, 'utf8').then(JSON.parse).catch(() => null);
const changed = JSON.stringify(old?.posts) !== JSON.stringify(posts);
if (changed || Date.now() - Date.parse(old.updated) > HEARTBEAT) {
  await writeFile(FILE, JSON.stringify({updated: new Date().toISOString(), blog: BLOG, tag: TAG, posts}, null, 1) + '\n');
}
console.log(`Постов с тегом «${TAG}»: ${posts.length}. ${changed ? 'Лента обновлена.' : 'Изменений нет.'}`);
