"""Az időjáráskártya vektorikonjai a Sopron-mintából."""
from functools import lru_cache
from PyQt6.QtCore import QRectF
from PyQt6.QtSvg import QSvgRenderer
from .idojaras import draw_weather

ICONS = {
    "rain": b"""<svg viewBox="0 0 80 80" width="100%" height="100%" aria-hidden="true">
                    <defs>
                        <linearGradient id="sky-cb" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stop-color="#cbd5e1" stop-opacity="0.9"/>
                            <stop offset="100%" stop-color="#475569" stop-opacity="0.82"/>
                        </linearGradient>
                        <linearGradient id="sky-cf" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stop-color="#ffffff"/>
                            <stop offset="100%" stop-color="#cbd5e1"/>
                        </linearGradient>
                        <linearGradient id="sky-dr" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stop-color="#e0f2fe"/>
                            <stop offset="100%" stop-color="#0ea5e9"/>
                        </linearGradient>
                    </defs>
                    <path d="M33 38h26c6 0 11-4.6 11-10.4 0-5.2-4-9.6-9.2-10.2C59.3 11.4 53.6 7 46.8 7c-7.3 0-13.4 5.2-14.6 12.2-5 .6-8.9 4.6-8.9 9.7 0 5 4.3 9.1 9.7 9.1z" fill="url(#sky-cb)"/>
                    <path d="M21 47h34c7.2 0 13-5.6 13-12.5 0-6.3-4.9-11.6-11.1-12.3C54.9 15.2 48.2 10 40 10c-8.7 0-16.1 6.2-17.5 14.5C15.6 25.3 10 30.8 10 37.8 10 43 14.9 47 21 47z" fill="url(#sky-cf)"/>
                    <line class="anim-drop" x1="27" y1="53" x2="23" y2="65" stroke="url(#sky-dr)" stroke-width="4" stroke-linecap="round"/>
                    <line class="anim-drop anim-drop-2" x1="41" y1="55" x2="37" y2="67" stroke="url(#sky-dr)" stroke-width="4" stroke-linecap="round"/>
                    <line class="anim-drop anim-drop-3" x1="55" y1="53" x2="51" y2="65" stroke="url(#sky-dr)" stroke-width="4" stroke-linecap="round"/>
                </svg>""",
    "storm": b"""<svg viewBox="0 0 80 80" width="100%" height="100%" aria-hidden="true">
                    <defs>
                        <linearGradient id="sky-sc" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stop-color="#e2e8f0"/>
                            <stop offset="100%" stop-color="#64748b"/>
                        </linearGradient>
                        <linearGradient id="sky-bl" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stop-color="#fef9c3"/>
                            <stop offset="50%" stop-color="#facc15"/>
                            <stop offset="100%" stop-color="#f97316"/>
                        </linearGradient>
                    </defs>
                    <path d="M21 45h34c7.2 0 13-5.6 13-12.5 0-6.3-4.9-11.6-11.1-12.3C54.9 13.2 48.2 8 40 8c-8.7 0-16.1 6.2-17.5 14.5C15.6 23.3 10 28.8 10 35.8 10 41 14.9 45 21 45z" fill="url(#sky-sc)"/>
                    <polygon class="anim-bolt" points="42,42 29,59 38,59 34,74 52,53 42,53" fill="url(#sky-bl)"/>
                </svg>""",
    "clear": b"""<svg viewBox="0 0 80 80" width="100%" height="100%" aria-hidden="true">
                    <defs>
                        <radialGradient id="sky-sh" cx="50%" cy="50%" r="50%">
                            <stop offset="0%" stop-color="#fef08a" stop-opacity="0.8"/>
                            <stop offset="65%" stop-color="#f59e0b" stop-opacity="0.28"/>
                            <stop offset="100%" stop-color="#f59e0b" stop-opacity="0"/>
                        </radialGradient>
                        <radialGradient id="sky-sc" cx="35%" cy="35%" r="65%">
                            <stop offset="0%" stop-color="#fef9c3"/>
                            <stop offset="50%" stop-color="#facc15"/>
                            <stop offset="100%" stop-color="#ea580c"/>
                        </radialGradient>
                    </defs>
                    <circle class="anim-sun-pulse" cx="40" cy="40" r="35" fill="url(#sky-sh)"/>
                    <circle cx="40" cy="40" r="20" fill="url(#sky-sc)"/>
                </svg>""",
    "snow": b"""<svg viewBox="0 0 80 80" width="100%" height="100%" aria-hidden="true">
                    <defs>
                        <linearGradient id="sky-sn" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stop-color="#ffffff"/>
                            <stop offset="100%" stop-color="#bae6fd"/>
                        </linearGradient>
                    </defs>
                    <path d="M21 47h34c7.2 0 13-5.6 13-12.5 0-6.3-4.9-11.6-11.1-12.3C54.9 15.2 48.2 10 40 10c-8.7 0-16.1 6.2-17.5 14.5C15.6 25.3 10 30.8 10 37.8 10 43 14.9 47 21 47z" fill="url(#sky-sn)"/>
                    <circle class="anim-drop" cx="27" cy="58" r="3.8" fill="#ffffff"/>
                    <circle class="anim-drop anim-drop-2" cx="41" cy="64" r="4.4" fill="#e0f2fe"/>
                    <circle class="anim-drop anim-drop-3" cx="55" cy="58" r="3.6" fill="#ffffff"/>
                </svg>""",
    "fog": b"""<svg viewBox="0 0 80 80" width="100%" height="100%" aria-hidden="true">
                    <defs>
                        <linearGradient id="sky-fg" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stop-color="#f8fafc"/>
                            <stop offset="100%" stop-color="#94a3b8"/>
                        </linearGradient>
                    </defs>
                    <path d="M21 44h34c7.2 0 13-5.6 13-12.5 0-6.3-4.9-11.6-11.1-12.3C54.9 12.2 48.2 7 40 7c-8.7 0-16.1 6.2-17.5 14.5C15.6 22.3 10 27.8 10 34.8 10 40 14.9 44 21 44z" fill="url(#sky-fg)"/>
                    <line x1="16" y1="54" x2="64" y2="54" stroke="#f1f5f9" stroke-width="5" stroke-linecap="round" opacity="0.9"/>
                    <line x1="24" y1="64" x2="68" y2="64" stroke="#cbd5e1" stroke-width="4.5" stroke-linecap="round" opacity="0.65"/>
                </svg>""",
    "partly": b"""<svg viewBox="0 0 80 80" width="100%" height="100%" aria-hidden="true">
                <defs>
                    <radialGradient id="sky-ps" cx="35%" cy="35%" r="65%">
                        <stop offset="0%" stop-color="#fef08a"/>
                        <stop offset="100%" stop-color="#f59e0b"/>
                    </radialGradient>
                    <linearGradient id="sky-pc" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stop-color="#ffffff"/>
                        <stop offset="100%" stop-color="#cbd5e1"/>
                    </linearGradient>
                </defs>
                <circle cx="52" cy="27" r="14" fill="url(#sky-ps)"/>
                <path d="M19 56h35c6.8 0 12.2-5.2 12.2-11.6 0-5.9-4.6-10.8-10.4-11.4C54 26.2 47.7 21.2 40.2 21.2c-8.2 0-15 5.8-16.3 13.6C17.4 35.6 12 40.8 12 47.2 12 52.1 15 56 19 56z" fill="url(#sky-pc)"/>
            </svg>""",
}


@lru_cache(maxsize=6)
def renderer(kind):
    return QSvgRenderer(ICONS[kind])


def weather_icon(p, x, y, size, kind, night=False):
    if kind == "drizzle":
        kind = "rain"
    if kind not in ICONS or (night and kind in ("partly", "clear")):
        draw_weather(p, x, y, size, kind, night)
    else:
        renderer(kind).render(p, QRectF(x, y, size, size))
