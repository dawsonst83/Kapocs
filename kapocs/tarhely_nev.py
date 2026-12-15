"""A letöltés szolgáltatójának rövid neve a kártyára (k2s, fastfile, rapidgator…)."""
import ipaddress
from urllib.parse import urlsplit

SHORT = {"k2s.cc": "k2s", "keep2share.cc": "k2s", "rg.to": "rapidgator", "ul.to": "uploaded",
         "nitro.download": "nitroflare", "youtu.be": "youtube", "drop.download": "dropapk"}
SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac", "edu"}


def _host(url):
    try:
        return (urlsplit(str(url or "")).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def short_host(host) -> str:
    for domain, name in SHORT.items():
        if host == domain or host.endswith("." + domain):
            return name
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    parts = host.split(".")
    if len(parts) < 2:
        return host
    take = 3 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in SECOND_LEVEL else 2
    return parts[-take][:20]


def provider(item) -> str:
    """Előbb az ismert fájltárhely (az oldal vagy a hivatkozó címe, mert a fájl gyakran más kiszolgálóról jön)."""
    from .fajltarhely import HOSTER_HOSTS
    hosts = [_host(getattr(item, name, "")) for name in ("page", "referrer", "url")]
    for host in hosts:
        if any(host == domain or host.endswith("." + domain) for domain in HOSTER_HOSTS):
            return short_host(host)
    return short_host(hosts[-1])
