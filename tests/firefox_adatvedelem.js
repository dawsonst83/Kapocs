"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const event = () => ({addListener(fn) { this.run = fn; }});
let policy = {ok: true, cookies: false}, reads = 0, cancels = 0;
const messages = [];
const browser = {
  webRequest: {onBeforeRequest: event(), onBeforeSendHeaders: event(),
               onAuthRequired: event(), onBeforeRedirect: event()},
  menus: {create() {}, onClicked: event()},
  downloads: {onCreated: event(), cancel() { cancels++; }, erase: async () => {}},
  cookies: {getAll() { reads++; return [{name: "id", value: "private"}]; }},
  storage: {local: {get: async () => ({enabled: true}), set: async () => {}}},
  browserAction: {setBadgeText() {}, setBadgeBackgroundColor() {}, setTitle() {}, onClicked: event()},
  runtime: {async sendNativeMessage(host, msg) {
    if (msg.action === "policy") return policy;
    messages.push(msg);
    return {ok: true};
  }}
};
const ctx = vm.createContext({browser, navigator: {userAgent: "test"}, URL});
for (const name of ["szabalyok", "hatter"])
  vm.runInContext(fs.readFileSync(__dirname + "/../kapocs/firefox/bovitmeny/" + name + ".js", "utf8"), ctx);

(async () => {
  await new Promise(resolve => setImmediate(resolve));
  const linkUrl = "https://example.org/a.zip";
  const manual = (incognito, menuItemId = "kapocs-sutik") =>
    browser.menus.onClicked.run({menuItemId, linkUrl}, {incognito});
  const auto = incognito => browser.downloads.onCreated.run({
    url: linkUrl, filename: "/tmp/a.zip", id: 1, incognito, state: "in_progress"
  });
  await manual(false);
  policy.cookies = true;
  await manual(true);
  await auto(true);
  policy.ok = false;
  await auto(false);
  await manual(false);
  assert.equal(reads + cancels + messages.length, 0);
  policy.ok = true;
  await auto(false);
  await manual(false, "kapocs-letoltes");
  assert.equal(cancels, 1);
  assert.equal(reads, 0);
  assert.equal(messages.length, 2);
  assert.ok(messages.every(m => !m.cookies.length && !m.referrer));
  await manual(false);
  assert.equal(reads, 1);
  assert.equal(messages[2].cookies[0].name, "id");
  await browser.browserAction.onClicked.run();
  await manual(false);
  await auto(false);
  assert.equal(messages.length, 3);
  assert.equal(reads, 1);
  console.log("ok");
})().catch(err => { console.error(err); process.exitCode = 1; });
