"""Az Élő tolmács beállításai. A hangja, a szövege és az előzménye nincs köztük: azokat alapból semmi nem őrzi meg."""

PREFIX = "tolmacs/"
SUBTITLE, VOICE, BOTH = "felirat", "hang", "mindketto"
MODES = ((SUBTITLE, "Felirat"), (VOICE, "Magyar hang"), (BOTH, "Mindkettő"))
LANGUAGES = (("", "Automatikus"), ("en", "Angol"), ("de", "Német"), ("fr", "Francia"), ("es", "Spanyol"), ("it", "Olasz"), ("hu", "Magyar"))
DEVICES = (("auto", "Automatikus"), ("cpu", "Processzor"), ("gpu", "NVIDIA videókártya"), ("eco", "Energiatakarékos"))
SIZES = (("kicsi", "Kicsi", 20), ("kozepes", "Közepes", 27), ("nagy", "Nagy", 36), ("orias", "Óriási", 48))
COLORS = (("#FFFFFF", "Fehér"), ("#FFE66B", "Sárga"), ("#8CF0E4", "Türkiz"), ("#111820", "Fekete"))
BACKS = (("#0B1420", "Sötét"), ("#FFFFFF", "Világos"), ("#0E4A5C", "Kékeszöld"))
PROFILES = {
    "eco": {"whisper": "whisper-tiny", "eszkoz": "auto", "kontextus": False},
    "normal": {"whisper": "whisper-small", "eszkoz": "auto", "kontextus": False},
    "ultra": {"whisper": "whisper-large-v3", "eszkoz": "auto", "kontextus": True},
}
DEFAULTS = {
    "profil": "custom", "felzarkozas": True,
    "gyorsitotar": False, "zajszures": True, "auto_tempo": True,
    "kontextus": False, "szotar": "",
    "forras": "", "forrasnev": "", "mikrofon": False, "nyelv": "", "mod": BOTH, "whisper": "whisper-small", "hang": "hang-anna", "eszkoz": "auto",
    "eredeti": 25, "magyar": 95, "sebesseg": 100, "halkitas": True, "lebego": True, "magyar_kihagyas": True, "elozmeny": False,
    "betu": "kozepes", "szin": "#FFFFFF", "hatter": "#0B1420", "fedes": 72, "eredeti_szoveg": True, "atkattinthato": False,
    "felirat_hely": "", "mini_hely": "", "mappa": "",
}
RANGES = {"eredeti": (0, 100), "magyar": (10, 100), "sebesseg": (70, 140), "fedes": (0, 100)}
CHOICES = {"profil": ["custom", "linked", *PROFILES], "mod": [m for m, _ in MODES], "nyelv": [c for c, _ in LANGUAGES], "eszkoz": [d for d, _ in DEVICES], "betu": [s[0] for s in SIZES],
           "szin": [c for c, _ in COLORS], "hatter": [c for c, _ in BACKS]}


class Options:
    """A QSettings fölött, típusos és ellenőrzött értékekkel; a hibás érték helyett az alapérték él."""

    def __init__(self, settings):
        self.settings = settings

    def __getitem__(self, key):
        if key in PROFILES["normal"]:
            mode = self["profil"]
            if mode == "linked":
                from ..profil import active
                mode = active(self.settings)
            if mode in PROFILES:
                return PROFILES[mode][key]
        return self.manual(key)

    def manual(self, key):
        base = DEFAULTS[key]
        try:
            value = self.settings.value(PREFIX + key, base, type=type(base))
        except (TypeError, ValueError):
            return base
        if key in RANGES:
            low, high = RANGES[key]
            return min(high, max(low, value))
        return value if key not in CHOICES or value in CHOICES[key] else base

    def __setitem__(self, key, value):
        assert key in DEFAULTS, key
        if key in PROFILES["normal"] and self["profil"] != "custom":
            # Kézi modellváltás az Élő tolmács ablakában.
            current = {k: self[k] for k in PROFILES["normal"]}
            self.settings.setValue(PREFIX + "profil", "custom")
            for k, v in current.items():
                self.settings.setValue(PREFIX + k, v)
        self.settings.setValue(PREFIX + key, value)

    @property
    def speaks(self) -> bool:
        return self["mod"] != SUBTITLE

    @property
    def shows(self) -> bool:
        """Kell-e a lebegő felirat."""
        return self["mod"] != VOICE and self["lebego"]
