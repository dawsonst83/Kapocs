"""A szabad asztal kezdőelrendezése, a helyi adatoktól függetlenül."""

import json
from pathlib import Path

from .szabad_racs import POSITIONS_KEY


def apply_initial_layout(dash, settings, columns, width, height):
    from ..kezdolap_racs import save_layout

    if settings.contains("home/layout") or settings.contains(POSITIONS_KEY):
        return

    preset = json.loads(Path(__file__).with_name("default-layout.json").read_text(encoding="utf-8"))
    aliases = {key: key for key in dash.defaults if not key.startswith("disk:")}
    if "disk:/" in dash.defaults:
        aliases["system-drive"] = "disk:/"
    drives = sorted(key for key in dash.defaults if key.startswith("disk:") and key != "disk:/")
    aliases.update({f"extra-drive-{index}": key for index, key in enumerate(drives, 1)})

    def remap_list(values):
        return [aliases[key] for key in values if key in aliases]

    def remap_fields(values):
        return {aliases[key]: value for key, value in values.items() if key in aliases}

    layout = dash.layout_data
    order = remap_list(preset["order"])
    layout["order"] = order + [key for key in layout["order"] if key not in order]
    layout["hidden"] = list(dict.fromkeys(layout["hidden"] + remap_list(preset["hidden"])))
    layout["span"].update({
        key: max(1, min(columns, round(span * columns / preset["columns"])))
        for key, span in remap_fields(preset["span"]).items()
    })
    for name in ("height", "rowspan"):
        layout[name].update(remap_fields(preset[name]))
    # Kisebb kijelzőn az elmentett sorrend és méretek alapján a rács pakolja be a kártyákat.
    if width >= 2800 and height >= 1250:
        scale = min(1.0, width / preset["width"], height / preset["height_reference"])
        positions = {
            key: [round(x * scale), round(y * scale)]
            for key, (x, y) in remap_fields(preset["positions"]).items()
        }
        # A Tisztítás közvetlenül a memória és a jelen lévő meghajtók alatt áll.
        if "clean" in positions:
            previous = next((key for key in ("extra-drive-2", "extra-drive-1", "mem")
                             if aliases.get(key) in positions), None)
            if previous:
                key = aliases[previous]
                positions["clean"][1] = positions[key][1] + layout["height"][key] + dash.grid.spacing()
        settings.setValue(POSITIONS_KEY, json.dumps(positions))
        settings.setValue(POSITIONS_KEY + "_pinned", remap_list(preset["pinned"]))
        settings.setValue(POSITIONS_KEY + "_gap", dash.grid.spacing())
    save_layout(settings, layout)
