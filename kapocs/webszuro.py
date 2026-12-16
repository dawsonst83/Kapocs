"""A webkártyák hirdetésszűrője: az ismert reklám- és mérőhálózatok kérései el sem indulnak, és a Google-hirdetések
üresen maradó helye eltűnik. Kártyánként kikapcsolható (Beállítások → Hirdetésszűrő).

Szándékosan óvatos: a kézzel megnyitott oldalt és a webhely saját kéréseit sosem tiltja, és kimaradnak azok a
hálózatok, amelyekre a weblapok működése is épül (Google Tag Manager, Facebook-belépés, videólejátszók).
"""
from PyQt6.QtWebEngineCore import QWebEngineScript, QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor

AD_HOSTS = frozenset("""
2mdn.net 33across.com 3lift.com a-ads.com adcash.com adform.net adkernel.com admaven.com adnxs.com adocean.pl adroll.com
adservice.google.com adskeeper.com adsrvr.org adsterra.com adsterratech.com adtng.com adverticum.net adxpansion.com
amazon-adsystem.com bidswitch.net bidvertiser.com bluekai.com casalemedia.com clickadu.com clickaine.com contextweb.com
criteo.com criteo.net doubleclick.net effectivecpmrate.com ero-advertising.com evadav.com exoclick.com exosrv.com
galaksion.com gemius.pl google-analytics.com googleadservices.com googlesyndication.com googletagservices.com gumgum.com
highperformanceformat.com hilltopads.com hilltopads.net hotjar.com id5-sync.com indexww.com juicyads.com lijit.com
media.net mgid.com moatads.com monetag.com onclickads.net onclkds.com openx.net outbrain.com plugrush.com popads.net
popcash.net popmyads.com profitablecpmrate.com propellerads.com propellerclick.com pubmatic.com pushame.com
pushground.com quantserve.com realsrv.com revcontent.com richpush.co rlcdn.com rubiconproject.com scorecardresearch.com
sharethrough.com smartadserver.com sovrn.com static.ads-twitter.com taboola.com teads.tv trafficjunky.net
trafficstars.com tsyndicate.com yieldlove.com yllix.com zeropark.com
""".split())
HIDE = "ins.adsbygoogle, iframe[id^='google_ads_iframe'], div[id^='div-gpt-ad'] { display: none !important; }"
SCRIPT_NAME = "kapocs-hirdetesszuro"
SCRIPT = f"""(() => {{
    try {{
        const sheet = new CSSStyleSheet();
        sheet.replaceSync({HIDE!r});
        document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
    }} catch (e) {{ /* e nélkül csak üres hely marad */ }}
}})();"""


def _clean(host) -> str:
    return str(host or "").lower().rstrip(".")


def is_ad_host(host) -> bool:
    """Önmaga vagy valamelyik fölöttes domainje szerepel a listán."""
    parts = _clean(host).split(".")
    return any(".".join(parts[i:]) in AD_HOSTS for i in range(len(parts) - 1))


def blocked(host, page_host, main_frame=False) -> bool:
    if main_frame or not is_ad_host(host):
        return False
    return _clean(host).split(".")[-2:] != _clean(page_host).split(".")[-2:]       # a saját webhelyén maradhat


class WebAdBlocker(QWebEngineUrlRequestInterceptor):
    """Egy lap szűrője. enabled: függvény, hogy a beállítás azonnal érvényes legyen; hit: minden kiszűrt kérésnél."""

    def __init__(self, page, enabled, hit=lambda: None):
        super().__init__(page)
        self.page, self.enabled, self.hit = page, enabled, hit
        page.setUrlRequestInterceptor(self)
        self.sync()

    def interceptRequest(self, info):
        main = info.resourceType() == QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame
        if self.enabled() and blocked(info.requestUrl().host(), info.firstPartyUrl().host(), main):
            info.block(True)
            self.hit()

    def sync(self):
        """Az üres hirdetéshelyeket elrejtő szkript a beállítás szerint; a következő betöltéskor érvényes."""
        scripts = self.page.scripts()
        for script in scripts.find(SCRIPT_NAME):
            scripts.remove(script)
        if self.enabled():
            script = QWebEngineScript()
            script.setName(SCRIPT_NAME)
            script.setSourceCode(SCRIPT)
            script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
            script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
            script.setRunsOnSubFrames(True)
            scripts.insert(script)
