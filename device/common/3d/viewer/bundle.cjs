// Bundle the 3D page of one product: node bundle.cjs <main|wireless|controller> <model.glb> <page.html>
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const esbuild = require('esbuild');

const [product, source, output] = process.argv.slice(2);
const dir = path.join(__dirname, product ?? '');
if (!product || !source?.endsWith('.glb') || !output || !fs.existsSync(path.join(dir, 'page.js'))) {
  throw new Error('Usage: node bundle.cjs <main|wireless|controller> <model.glb> <page.html>');
}
const model = zlib.gzipSync(fs.readFileSync(source), {level: 5}).toString('base64');

// The product description, for what the page shows before its script runs.
const described = {exports: {}};
new Function('module', 'exports', esbuild.buildSync({
  entryPoints: [path.join(dir, 'page.js')], bundle: true, platform: 'node', format: 'cjs', write: false,
}).outputFiles[0].text)(described, described.exports);
const info = described.exports.default;

const threeDir = path.resolve(path.dirname(require.resolve('three')), '..');
const license = fs.readFileSync(path.join(threeDir, 'LICENSE'), 'utf8');
const js = esbuild.buildSync({
  stdin: {contents: `import {start} from './viewer.js'; import product from './${product}/page.js'; start(product);`,
          resolveDir: __dirname, loader: 'js'},
  bundle: true, minify: true, write: false, banner: {js: '/*' + license + '*/'},
}).outputFiles[0].text;

const text = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'})[c]);
const html = fs.readFileSync(path.join(__dirname, 'page.html'), 'utf8')
  .replaceAll('@@TITLE@@', () => text(info.title))
  .replace('@@ACCENT@@', () => text(info.accent))
  .replace('@@GLB@@', () => model)
  .replace('@@JS@@', () => js.replace(/<\/script/gi, '<\\/script'));
fs.writeFileSync(output, html);
