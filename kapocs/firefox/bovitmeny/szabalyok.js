/* Kapocs letöltő – mely letöltéseket hagyjuk a Firefoxnál.
 * A Kapocs a letöltést elölről, sima GET kéréssel kéri el újra. Ami így nem tölthető le
 * (egyszer használatos link, űrlappal indított letöltés, HTTPS→HTTP átirányítás, fejlécben
 * átadott bejelentkezés), azt a Firefox tölti le, mintha a bővítmény ott sem lenne.
 * Böngészőben és Node-ban (próbák) is fut. */
"use strict";

// Fájltárhelyek, amelyek a captcha / várakozás után egyetlen kérésre érvényes linket adnak:
// azt a Firefox első kérése elhasználja, a Kapocs már 404-et vagy 403-at kapna.
const ONE_SHOT_HOSTS = [
  "filejoker.net", "rapidgator.net", "rg.to", "nitroflare.com", "nitro.download", "katfile.com", "katfile.cloud",
  "turbobit.net", "turbobit.cc", "hitfile.net", "uploaded.net", "ul.to", "ddownload.com",
  "1fichier.com", "alfafile.net", "fikper.com", "filefox.cc", "hexupload.net", "uploadgig.com",
  "keep2share.cc", "k2s.cc", "fboom.me", "tezfiles.com", "filespace.com", "dropapk.to",
  "drop.download", "usersdrive.com", "clicknupload.click", "clicknupload.to", "mexa.sh",
  "wupfile.com", "uploadrar.com", "rosefile.net", "filestore.me", "daofile.com", "fastfile.cc"
];

const REASONS = {
  oneShot: "egyszer használatos link (fájltárhely)",
  post: "űrlappal (nem GET kéréssel) indított letöltés",
  downgrade: "HTTPS-ről HTTP-re irányító link",
  auth: "fejlécben átadott bejelentkezés"
};

function hostOf(url) {
  try {
    return new URL(url).hostname.toLowerCase().replace(/\.$/, "");
  } catch (e) {
    return "";
  }
}

function isOneShotHost(url, hosts = ONE_SHOT_HOSTS) {
  const h = hostOf(url);
  return !!h && hosts.some(d => h === d || h.endsWith("." + d));
}

/* Ha a letöltés a Firefoxnál marad, az okát adja vissza, különben "".
 * flags: a letöltés kéréséről a webRequest-ből gyűjtött jelzők ({post, downgrade, auth}). */
function keepInFirefox(item, flags = {}) {
  if (isOneShotHost(item.url) || isOneShotHost(item.referrer || "")) return REASONS.oneShot;
  if (flags.post) return REASONS.post;
  if (flags.downgrade) return REASONS.downgrade;
  if (flags.auth) return REASONS.auth;
  return "";
}

/* A kérések jelzői, URL szerint visszakereshetően (az átirányítások minden állomásával).
 * Csak a megjelölt kéréseket őrzi, és csak rövid ideig: a letöltés ezek után másodperceken
 * belül létrejön. */
class RequestFlags {
  constructor(ttlMs = 120000, now = () => Date.now()) {
    this.ttl = ttlMs;
    this.now = now;
    this.byRequest = new Map();     // requestId → {flags, urls, t}
    this.byUrl = new Map();         // url → ugyanaz az objektum
  }
  _entry(requestId, url) {
    let e = this.byRequest.get(requestId);
    if (!e) {
      e = {flags: {}, urls: new Set(), t: this.now()};
      this.byRequest.set(requestId, e);
    }
    if (url) this._link(e, url);
    return e;
  }
  _link(e, url) {
    e.urls.add(url);
    this.byUrl.set(url, e);
  }
  mark(requestId, url, flag) {
    this.prune();
    const e = this._entry(requestId, url);
    e.flags[flag] = true;
    e.t = this.now();
  }
  redirect(requestId, from, to) {
    this.prune();
    let downgrade = false;
    try {
      downgrade = new URL(from).protocol === "https:" && new URL(to).protocol === "http:";
    } catch (e) { /* hibás URL: nem jelölünk */ }
    if (!downgrade && !this.byRequest.has(requestId)) return;   // jelöletlen kérés: nem kell
    const e = this._entry(requestId, from);
    this._link(e, to);
    if (downgrade) e.flags.downgrade = true;
    e.t = this.now();
  }
  forUrl(url) {
    this.prune();
    const e = this.byUrl.get(url);
    return e ? e.flags : {};
  }
  prune() {
    const limit = this.now() - this.ttl;
    for (const [id, e] of this.byRequest) {
      if (e.t >= limit) continue;
      this.byRequest.delete(id);
      for (const u of e.urls) if (this.byUrl.get(u) === e) this.byUrl.delete(u);
    }
  }
}

if (typeof module !== "undefined") {
  module.exports = {ONE_SHOT_HOSTS, REASONS, hostOf, isOneShotHost, keepInFirefox, RequestFlags};
}
