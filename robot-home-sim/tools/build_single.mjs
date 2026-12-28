// Build the single-file deliverable: index.html = template + inlined CSS + bundled JS + embedded robot assets.
// Usage: node tools/build_single.mjs   (expects esbuild resolvable; set ESBUILD_PATH to its module dir if outside node_modules)
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { createRequire } from 'node:module';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(import.meta.url);
const esbuildPath = process.env.ESBUILD_PATH || null;
const esbuild = esbuildPath ? require(path.join(esbuildPath, 'node_modules', 'esbuild')) : require('esbuild');

const templatePath = path.join(ROOT, 'index.dev.html');
if (!existsSync(templatePath)) throw new Error('missing index.dev.html (the dev template)');
const template = readFileSync(templatePath, 'utf8');
const css = readFileSync(path.join(ROOT, 'styles.css'), 'utf8');

const assetDir = path.join(ROOT, 'assets', 'leneo');
const embed = {};
for (const name of ['robot_model.json', 'robot_meshes.json']) {
  embed[name] = JSON.parse(readFileSync(path.join(assetDir, name), 'utf8'));
}
embed['robot_meshes.bin'] = readFileSync(path.join(assetDir, 'robot_meshes.bin')).toString('base64');

const result = await esbuild.build({
  entryPoints: [path.join(ROOT, 'src', 'main.js')],
  bundle: true,
  format: 'iife',
  target: 'es2020',
  minify: true,
  legalComments: 'none',
  write: false,
  logLevel: 'warning',
  // the bundle is an inline classic script: resolve import.meta.url to the page URL
  define: { 'import.meta.url': 'document.baseURI' },
});
let js = result.outputFiles[0].text;
// never let an inline </script> inside the bundle terminate the tag early
js = js.replace(/<\/script/gi, '<\\/script');
const embedJson = JSON.stringify(embed).replace(/<\/script/gi, '<\\/script');
const replaceOnce = (s, needle, value) => {
  const i = s.indexOf(needle);
  if (i < 0) throw new Error('template placeholder not found: ' + needle);
  return s.slice(0, i) + value + s.slice(i + needle.length);
};

let html = template;
html = html.replace(/[ \t]*<link rel="stylesheet" href="\.\/styles\.css" \/>\r?\n?/, '');
html = html.replace(/[ \t]*<script type="importmap">[\s\S]*?<\/script>\r?\n?/, '');
html = replaceOnce(html, '<script type="module" src="./src/main.js"></script>',
  `<script>window.__LENEO_EMBED__ = ${embedJson};</script>\n  <script>\n${js}\n  </script>`);
html = html.replace('</head>', `  <style>\n${css}\n  </style>\n</head>`);
writeFileSync(path.join(ROOT, 'index.html'), html, 'utf8');
// also deliver a copy with a descriptive name under dist/
import { mkdirSync, copyFileSync } from 'node:fs';
mkdirSync(path.join(ROOT, 'dist'), { recursive: true });
copyFileSync(path.join(ROOT, 'index.html'), path.join(ROOT, 'dist', 'robot_home_sim.html'));
console.log('built index.html', (html.length / 1024).toFixed(0) + ' KB');
