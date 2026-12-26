"""Induláskor előre, külön szálon elkezdett lekérdezések.

A videókártya nevét és az asztal háttérképét külső programok mondják meg. Amíg a Qt és a böngészőmotor töltődik,
ezek a háttérben elkészülnek, így a főablak felépítése nem áll meg rájuk várva. Ami itt fut, az nem hozhat létre
grafikus elemet: az mindig a Qt főszálán készül."""
import threading

_jobs = {}


class _Job(threading.Thread):
    def __init__(self, name, work):
        super().__init__(name="kapocs-" + name, daemon=True)
        self.work, self.ok, self.value = work, False, None

    def run(self):
        try:
            self.value = self.work()
            self.ok = True
        except Exception:                                # noqa: BLE001 – hibánál a take() a megszokott úton kérdez
            pass


def start(name, work):
    _jobs[name] = job = _Job(name, work)
    job.start()


def take(name, work):
    """Az előre lekérdezett érték, egyszer; ha nincs ilyen vagy hibára futott, most kérdezi le."""
    job = _jobs.pop(name, None)
    if job is not None:
        job.join()
        if job.ok:
            return job.value
    return work()
