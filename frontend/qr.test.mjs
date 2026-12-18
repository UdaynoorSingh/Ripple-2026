import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { QRCodeSVG } from 'qrcode.react';
import jsQR from 'jsqr';
import { extractGuestIdFromQr } from './lib/operations.ts';

// Decode a raster of the actual SVG module path using an independent reader.
for (const url of [
  'http://127.0.0.1:3000/pass?guestId=G003',
  'https://event.example/pass?guestId=G001#pass=' + 'a'.repeat(64) + '.1800000000.' + 'f'.repeat(64),
]) {
  test('Round trip ' + new URL(url).host, () => {
    const svg = renderToStaticMarkup(createElement(QRCodeSVG, {
      value: url, level: 'M', marginSize: 4, size: 152, fgColor: '#123731',
    }));
    const scale = 6;
    const size = Number(svg.match(/viewBox="0 0 (\d+)/)[1]) * scale;
    const pixels = new Uint8ClampedArray(size * size * 4).fill(255);
    const pattern = svg.match(/fill="#123731" d="([^"]+)"/)[1];
    for (const [, x, y, length] of pattern.matchAll(/M(\d+)[, ](\d+) ?h(\d+)v1H\d+z/g)) {
      for (let row = +y * scale; row < (+y + 1) * scale; row++) {
        for (let col = +x * scale; col < (+x + +length) * scale; col++) {
          pixels.set([18, 55, 49, 255], (row * size + col) * 4);
        }
      }
    }
    const decoded = jsQR(pixels, size, size)?.data;
    assert.equal(decoded, url);
    assert.equal(extractGuestIdFromQr(decoded), new URL(url).searchParams.get('guestId'));
  });
}

test('extractGuestIdFromQr parses raw RIPPLE QR payloads and direct IDs', () => {
  assert.equal(extractGuestIdFromQr('RIPPLE:2026-12-19:G001:Hall-A:A1:v2'), 'G001');
  assert.equal(extractGuestIdFromQr('vip12'), 'VIP12');
  assert.equal(extractGuestIdFromQr('not-a-guest-qr'), null);
});
