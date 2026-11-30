// Build the public Cloudflare Pages site in public-site/: current UI assets and the Git revision.
// /api/* goes through functions/api/[[path]].js. Cloudflare runs this build when GitHub Actions
// "Publiceer op Cloudflare Pages" calls the deploy hook; builds on push are switched off in Cloudflare.
import {mkdirSync, copyFileSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {execFileSync} from 'node:child_process';
const output = 'public-site';
rmSync(output, {recursive: true, force: true});
mkdirSync(output, {recursive: true});
const files = [
  ['index.html', 'index.html'],
  ['radar.js', 'radar.js'],
  ['briefing.html', 'briefing.html'],
  ['briefing.js', 'briefing.js'],
  ['placement.js', 'placement.js'],
  ['followed.js', 'followed.js'],
  ['guide.js', 'guide.js'],
  ['transitie_demo.js', 'transitie-demo.js'],
  ['start.js', 'start.js'],
  ['beleid.js', 'beleid.js'],
  ['taak.js', 'taak.js'],
  ['kaart.js', 'kaart.js'],
  ['prototype_pages.js', 'prototype-pages.js'],
  ['public_access.js', 'public-access.js'],
  ['graph_lab.html', 'graph-lab.html'],
  ['graph_lab.js', 'graph-lab.js'],
];
// Pages with their own address: Cloudflare serves /briefing and /graph-lab from these files.
const pages = ['index.html', 'briefing.html', 'graph-lab.html'];
for (const [source, target] of files) copyFileSync(`src/radar_app/${source}`, `${output}/${target}`);
// Stop the build when a page loads a script that is not published.
for (const page of pages) {
  const html = readFileSync(`${output}/${page}`, 'utf8');
  const missing = [...html.matchAll(/<script src="\/([^"]+)"/g)].map(match => match[1])
    .filter(name => !files.some(([, target]) => target === name));
  if (missing.length) throw new Error(`Niet gepubliceerde scripts in ${page}: ${missing.join(', ')}`);
}
// The public copy always runs in public mode: no admin, public job transport.
const marker = '<script src="/public-access.js"></script>';
for (const page of pages) {
  const text = readFileSync(`${output}/${page}`, 'utf8');
  if (text.split(marker).length !== 2) throw new Error(`${page} laadt public-access.js niet precies één keer.`);
  writeFileSync(`${output}/${page}`, text.replace(marker, `<script>window.RADAR_PUBLIC_ENTRY = true;</script>${marker}`));
}
writeFileSync(`${output}/_headers`, '/\n  Cache-Control: no-cache\n/release.json\n  Cache-Control: no-store\n');
const revision = process.env.CF_PAGES_COMMIT_SHA || process.env.GITHUB_SHA || execFileSync('git', ['rev-parse', 'HEAD'], {encoding: 'utf8'}).trim();
writeFileSync(`${output}/release.json`, JSON.stringify({revision}) + '\n');
console.log(`Public site built for ${revision}`);
