#include <LayerShellQt/Window>
#include <QWindow>

extern "C" bool kapocs_attach_to_desktop(QWindow *window, int side, int extent)
{
    if (!window || window->isVisible()) {
        return false;
    }

    auto *surface = LayerShellQt::Window::get(window);
    if (!surface) {
        return false;
    }
    using Layer = LayerShellQt::Window;
    surface->setScope(QStringLiteral("kapocs-desktop"));
    surface->setLayer(Layer::LayerBottom);
    Layer::Anchors anchors(Layer::AnchorBottom);
    if (side == 2) {
        anchors |= Layer::AnchorLeft;
        anchors |= Layer::AnchorRight;
        surface->setDesiredSize(QSize(0, extent));
    } else {
        anchors |= Layer::AnchorTop;
        if (side <= 0) {
            anchors |= Layer::AnchorLeft;
        }
        if (side >= 0) {
            anchors |= Layer::AnchorRight;
        }
        surface->setDesiredSize(QSize(side == 0 ? 0 : extent, 0));
    }
    surface->setAnchors(anchors);
    surface->setExclusiveZone(-1);
    surface->setKeyboardInteractivity(Layer::KeyboardInteractivityOnDemand);
    surface->setActivateOnShow(false);
    return true;
}

// Képernyővédő: egy teljes képernyő, minden ablak és a panel fölött; a billentyűket is ez kapja.
extern "C" bool kapocs_cover_screen(QWindow *window)
{
    if (!window || window->isVisible()) {
        return false;
    }

    auto *surface = LayerShellQt::Window::get(window);
    if (!surface) {
        return false;
    }
    using Layer = LayerShellQt::Window;
    surface->setScope(QStringLiteral("kapocs-screensaver"));
    surface->setLayer(Layer::LayerOverlay);
    Layer::Anchors anchors(Layer::AnchorTop);
    anchors |= Layer::AnchorBottom;
    anchors |= Layer::AnchorLeft;
    anchors |= Layer::AnchorRight;
    surface->setAnchors(anchors);
    surface->setDesiredSize(QSize(0, 0));
    surface->setExclusiveZone(-1);
    surface->setKeyboardInteractivity(Layer::KeyboardInteractivityExclusive);
    return true;
}

// Kis ablak a képernyő (x, y) pontján. level: 0 az ablakok mögött, 1 az ablakok fölött, 2 a teljes képernyősek
// fölött is. keys: kattintásra a billentyűket is megkapja. A már látható ablaknál csak a helyét és a méretét módosítja.
static bool floatWindow(QWindow *window, int x, int y, int width, int height, int level, bool keys)
{
    if (!window) {
        return false;
    }

    auto *surface = LayerShellQt::Window::get(window);
    if (!surface) {
        return false;
    }
    using Layer = LayerShellQt::Window;
    if (!window->isVisible()) {
        surface->setScope(keys ? QStringLiteral("kapocs-note") : QStringLiteral("kapocs-meter"));
        surface->setLayer(level == 0 ? Layer::LayerBottom : level == 1 ? Layer::LayerTop : Layer::LayerOverlay);
        Layer::Anchors anchors(Layer::AnchorTop);
        anchors |= Layer::AnchorLeft;
        surface->setAnchors(anchors);
        surface->setExclusiveZone(-1);
        surface->setKeyboardInteractivity(keys ? Layer::KeyboardInteractivityOnDemand : Layer::KeyboardInteractivityNone);
        surface->setActivateOnShow(false);
    }
    surface->setDesiredSize(QSize(width, height));
    surface->setMargins(QMargins(x, y, 0, 0));
    return true;
}

// Kis mérők és a Kapocs polc: billentyűzet nélkül.
extern "C" bool kapocs_float_window(QWindow *window, int x, int y, int width, int height, int level)
{
    return floatWindow(window, x, y, width, height, level, false);
}

// Lebegő jegyzetek: írni is lehet beléjük.
extern "C" bool kapocs_float_note(QWindow *window, int x, int y, int width, int height, int level)
{
    return floatWindow(window, x, y, width, height, level, true);
}
