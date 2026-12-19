/* Kapocs letöltő – a Firefox letöltéseit a Kapocsnak adja át (natív üzenetküldéssel).
 * Ha a Kapocs nem érhető el, a letöltés visszakerül a Firefoxhoz, így semmi nem vész el. */
"use strict";

const HOST = "kapocs";
const ignoreOnce = new Set();      // a Firefoxnak visszaadott linkek: ezeket nem vesszük át újra
let enabled = false;
const requestFlags = new RequestFlags();   // szabalyok.js

// A letöltés kérésének figyelése: amit a Kapocs nem tudna újra elkérni, azt megjelöljük.
const WATCH = {urls: ["<all_urls>"], types: ["main_frame", "sub_frame", "other"]};
browser.webRequest.onBeforeRequest.addListener(d => {
  if (!enabled || d.incognito) return;
  if (d.method && d.method.toUpperCase() !== "GET") requestFlags.mark(d.requestId, d.url, "post");
}, WATCH);
browser.webRequest.onBeforeSendHeaders.addListener(d => {
  if (!enabled || d.incognito) return;
  if ((d.requestHeaders || []).some(h => ["authorization", "cookie"].includes(h.name.toLowerCase()))) {
    requestFlags.mark(d.requestId, d.url, "auth");
  }
}, WATCH, ["requestHeaders"]);
browser.webRequest.onAuthRequired.addListener(d => {
  if (!enabled || d.incognito) return;
  requestFlags.mark(d.requestId, d.url, "auth");
}, WATCH);
browser.webRequest.onBeforeRedirect.addListener(d => {
  if (!enabled || d.incognito) return;
  requestFlags.redirect(d.requestId, d.url, d.redirectUrl);
}, WATCH);

function refreshButton() {
  browser.browserAction.setBadgeText({text: enabled ? "" : "KI"});
  browser.browserAction.setBadgeBackgroundColor({color: "#6B7280"});
  browser.browserAction.setTitle({
    title: enabled
      ? "Kapocs letöltő: BE – a letöltések a Kapocsba mennek (kattints a kikapcsoláshoz)"
      : "Kapocs letöltő: KI – a Firefox tölt le (kattints a bekapcsoláshoz)"
  });
}

browser.storage.local.get({enabled: true}).then(v => { enabled = v.enabled; refreshButton(); });

browser.browserAction.onClicked.addListener(async () => {
  enabled = !enabled;
  await browser.storage.local.set({enabled});
  refreshButton();
});

function isWeb(url) {
  return /^https?:\/\//i.test(url || "");
}

function splitPath(p) {
  if (!p) return ["", ""];
  const i = Math.max(p.lastIndexOf("/"), p.lastIndexOf("\\"));
  return i < 0 ? ["", p] : [p.slice(0, i), p.slice(i + 1)];
}

async function cookiesFor(url, storeId) {
  try {
    const q = {url, firstPartyDomain: null};
    if (storeId) q.storeId = storeId;
    const list = await browser.cookies.getAll(q);
    return list.map(c => ({name: c.name, value: c.value, domain: c.domain, path: c.path,
                           secure: c.secure, hostOnly: c.hostOnly}));
  } catch (e) {
    return [];
  }
}

async function allowed(withCookies = false) {
  if (!enabled) return false;
  const policy = await browser.runtime.sendNativeMessage(HOST, {action: "policy"});
  return enabled && policy && policy.ok && (!withCookies || policy.cookies === true);
}

async function handOver({url, filename = "", folder = "", storeId = "", withCookies = false}) {
  const cookies = withCookies ? await cookiesFor(url, storeId) : [];
  if (!enabled) throw new Error("Kikapcsolva");
  const msg = {action: "download", protocol: 2, private: false, withCookies,
               url, filename, folder, cookies, ua: navigator.userAgent};
  const reply = await browser.runtime.sendNativeMessage(HOST, msg);
  if (!reply || !reply.ok) {
    throw new Error((reply && reply.error) || "a Kapocs nem válaszolt");
  }
}

browser.downloads.onCreated.addListener(async item => {
  if (!enabled || item.incognito !== false || !isWeb(item.url)) return;
  if (ignoreOnce.delete(item.url)) return;
  if (item.state !== "in_progress") return;
  const reason = keepInFirefox(item, requestFlags.forUrl(item.url));
  if (reason) {
    console.info("Kapocs letöltő: a Firefoxnál marad –", reason);
    return;
  }
  try {
    if (!await allowed()) return;
    await browser.downloads.cancel(item.id);
  } catch (e) {
    return;                                       // már kész vagy nem állítható meg: maradjon
  }
  const [folder, filename] = splitPath(item.filename);
  try {
    await handOver({url: item.url, filename, folder,
                    storeId: item.cookieStoreId || ""});
    browser.downloads.erase({id: item.id}).catch(() => {});
  } catch (e) {
    console.warn("Kapocs letöltő: visszaadom a Firefoxnak –", e);
    browser.downloads.erase({id: item.id}).catch(() => {});
    ignoreOnce.add(item.url);
    const opts = {url: item.url, saveAs: false};
    if (filename) opts.filename = filename;
    if (item.cookieStoreId) opts.cookieStoreId = item.cookieStoreId;
    browser.downloads.download(opts).catch(() => ignoreOnce.delete(item.url));
  }
});

browser.menus.create({
  id: "kapocs-letoltes",
  title: "Letöltés Kapoccsal",
  contexts: ["link", "image", "video", "audio"]
});

browser.menus.create({
  id: "kapocs-sutik",
  title: "Letöltés Kapoccsal és sütikkel (csak most)",
  contexts: ["link"], targetUrlPatterns: ["https://*/*"]
});

browser.menus.onClicked.addListener(async (info, tab) => {
  if (!enabled || !tab || tab.incognito !== false ||
      !["kapocs-letoltes", "kapocs-sutik"].includes(info.menuItemId)) return;
  const url = info.linkUrl || info.srcUrl;
  const withCookies = info.menuItemId === "kapocs-sutik";
  if (!isWeb(url) || (withCookies && !/^https:\/\//i.test(url))) return;
  try {
    if (!await allowed(withCookies)) return;
    await handOver({url, withCookies, storeId: tab.cookieStoreId || ""});
  } catch (e) {
    console.warn("Kapocs letöltő: az átadás meghiúsult");
  }
});
