// Reads image dimensions (JPEG/PNG headers) from public/img -> src/img-dims.json
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const dir = join(root, 'public', 'img');
const out = {};
function jpeg(b) {
  let i = 2;
  while (i < b.length) {
    if (b[i] !== 0xff) { i++; continue; }
    const m = b[i + 1];
    if (m >= 0xc0 && m <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(m)) return [b.readUInt16BE(i + 7), b.readUInt16BE(i + 5)];
    i += 2 + b.readUInt16BE(i + 2);
  }
}
for (const f of readdirSync(dir)) {
  const b = readFileSync(join(dir, f));
  let d;
  if (b[0] === 0x89 && b[1] === 0x50) d = [b.readUInt32BE(16), b.readUInt32BE(20)];
  else if (b[0] === 0xff && b[1] === 0xd8) d = jpeg(b);
  if (d) out['img/' + f] = d;
}
writeFileSync(join(root, 'src', 'img-dims.json'), JSON.stringify(out, null, 1));
console.log('dims:', Object.keys(out).length, 'images');
