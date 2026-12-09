/* A Kapocs letöltő bővítmény szabályainak próbája (Node). Indítás: node bovitmeny_szabalyok.js <szabalyok.js> */
"use strict";
const assert = require("assert");
const {keepInFirefox, isOneShotHost, RequestFlags, REASONS} = require(require("path").resolve(process.argv[2]));

// Fájltárhelyek: a letöltő aldomainje és a hivatkozó oldal is számít
assert.strictEqual(keepInFirefox({url: "https://s65.rapidgator.net/download/b642ab59",
                                  referrer: "https://rapidgator.net/download/captcha"}), REASONS.oneShot);
assert.strictEqual(keepInFirefox({url: "https://cdn-77.example-cdn.com/f/abc",
                                  referrer: "https://k2s.cc/file/xyz"}), REASONS.oneShot);
assert.ok(!isOneShotHost("https://notrapidgator.net/x"));          // csak pontos domain vagy aldomain
assert.ok(!isOneShotHost("https://rapidgator.net.evil.com/x"));
assert.ok(!isOneShotHost("nem url"));
assert.strictEqual(keepInFirefox({url: "https://github.com/a/b/releases/download/v1/x.tar.gz",
                                  referrer: "https://github.com/a/b/releases"}), "");

// Jelzők: POST, bejelentkezés, HTTPS→HTTP átirányítás – az átirányítás minden állomásán
let t = 0;
const f = new RequestFlags(1000, () => t);
f.mark("1", "https://bank.example/export", "post");
f.redirect("1", "https://bank.example/export", "https://bank.example/files/kivonat.pdf");
assert.strictEqual(keepInFirefox({url: "https://bank.example/files/kivonat.pdf"},
                                 f.forUrl("https://bank.example/files/kivonat.pdf")), REASONS.post);
assert.strictEqual(keepInFirefox({url: "https://bank.example/export"},
                                 f.forUrl("https://bank.example/export")), REASONS.post);

f.redirect("2", "https://mirror.example/f.iso", "http://old-mirror.example/f.iso");
assert.strictEqual(keepInFirefox({url: "http://old-mirror.example/f.iso"},
                                 f.forUrl("http://old-mirror.example/f.iso")), REASONS.downgrade);
assert.strictEqual(keepInFirefox({url: "https://mirror.example/f.iso"},
                                 f.forUrl("https://mirror.example/f.iso")), REASONS.downgrade);

f.redirect("3", "http://plain.example/a", "https://plain.example/a");       // jelöletlen, nem tárolja
assert.deepStrictEqual(f.forUrl("https://plain.example/a"), {});
assert.ok(!f.byRequest.has("3"));

f.mark("4", "https://api.example/file", "auth");
assert.strictEqual(keepInFirefox({url: "https://api.example/file"}, f.forUrl("https://api.example/file")),
                   REASONS.auth);

// Lejárat: a régi jelzők eltűnnek
t = 5000;
assert.deepStrictEqual(f.forUrl("https://bank.example/files/kivonat.pdf"), {});
assert.strictEqual(f.byRequest.size, 0);
assert.strictEqual(f.byUrl.size, 0);
console.log("ok");
