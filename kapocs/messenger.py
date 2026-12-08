"""Messenger: a szolgáltatások (weboldalak) és a beágyazott böngészőlap."""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403

# ================================================================ szolgáltatás (Messenger)
class Service:
    def __init__(self, key, name, url, domains, color):
        self.key, self.name, self.url, self.domains = key, name, url, domains
        self.icon = mac_tile_icon("message-circle", color, fallback=lambda: draw_service_icon(color))
        self.count = 0
        self.profile = None
        self.view = None
        self.button = None

    def allowed(self, url: QUrl) -> bool:
        h = url.host().lower()
        return any(h == d or h.endswith("." + d) for d in self.domains)

    def is_external(self, url: QUrl) -> bool:
        return redirect_target(url) is not None or not self.allowed(url)


class Page(QWebEnginePage):
    def __init__(self, svc: Service, ctrl, parent=None):
        super().__init__(svc.profile, parent)
        self.svc, self.ctrl = svc, ctrl
        ctrl.pages.add(self)
        self.destroyed.connect(lambda _=None, p=self: ctrl.pages.discard(p))
        if QWebEnginePermission is not None and hasattr(self, "permissionRequested"):
            self.permissionRequested.connect(self._on_permission)
        else:
            self.featurePermissionRequested.connect(self._on_feature)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if (nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
                and self.svc.is_external(url)):
            open_external(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def createWindow(self, _type):
        return self.ctrl.new_popup_page(self.svc)

    def _on_permission(self, perm):
        T = QWebEnginePermission.PermissionType
        ok = {getattr(T, n) for n in PERMISSION_NAMES if hasattr(T, n)}
        if self.svc.allowed(perm.origin()) and perm.permissionType() in ok:
            perm.grant()
        else:
            perm.deny()

    def _on_feature(self, origin, feature):
        F = QWebEnginePage.Feature
        P = QWebEnginePage.PermissionPolicy
        ok = {getattr(F, n) for n in PERMISSION_NAMES if hasattr(F, n)}
        policy = (P.PermissionGrantedByUser
                  if self.svc.allowed(origin) and feature in ok
                  else P.PermissionDeniedByUser)
        self.setFeaturePermission(origin, feature, policy)


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
