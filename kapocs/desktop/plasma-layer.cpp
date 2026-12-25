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

// Kis mérők: kis ablak a képernyő (x, y) pontján. level: 0 az ablakok mögött, 1 az ablakok fölött, 2 a teljes
// képernyősek fölött is. A már látható ablaknál csak a helyét módosítja.
extern "C" bool kapocs_float_window(QWindow *window, int x, int y, int width, int height, int level)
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
        surface->setScope(QStringLiteral("kapocs-meter"));
        surface->setLayer(level == 0 ? Layer::LayerBottom : level == 1 ? Layer::LayerTop : Layer::LayerOverlay);
        Layer::Anchors anchors(Layer::AnchorTop);
        anchors |= Layer::AnchorLeft;
        surface->setAnchors(anchors);
        surface->setDesiredSize(QSize(width, height));
        surface->setExclusiveZone(-1);
        surface->setKeyboardInteractivity(Layer::KeyboardInteractivityNone);
        surface->setActivateOnShow(false);
    }
    surface->setMargins(QMargins(x, y, 0, 0));
    return true;
}
