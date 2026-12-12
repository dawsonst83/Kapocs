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
