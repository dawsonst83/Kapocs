"use strict";

const marker = /^kapocs-quick-slide:({?[0-9a-f-]{36}}?):({?[0-9a-f-]{36}}?)$/i;
let outgoing = null;
let translation = null;
let fade = null;

function clearSlide() {
    if (!outgoing) return;
    const window = outgoing;
    outgoing = null;
    effects.setElevatedWindow(window, false);
    if (translation !== null) cancel(translation);
    if (fade !== null) cancel(fade);
    translation = null;
    fade = null;
}

effects.windowAdded.connect(function (trigger) {
    const ids = trigger.caption.match(marker);
    if (!ids || !trigger.windowClass.toLowerCase().split(" ").includes("kapocs")) return;

    const previous = effects.findWindow(ids[1]);
    const next = effects.findWindow(ids[2]);
    if (effects.hasActiveFullScreenEffect || !previous || !next || previous === next ||
        !previous.normalWindow || !next.normalWindow || !previous.visible ||
        previous.fullScreen || next.fullScreen || previous.screen !== next.screen) return;

    clearSlide();
    outgoing = previous;
    effects.setElevatedWindow(previous, true);
    translation = animate({
        window: previous,
        type: Effect.Translation,
        curve: QEasingCurve.InOutCubic,
        duration: 2000,
        from: { value1: 0, value2: 0 },
        to: { value1: 0, value2: previous.height + 16 }
    })[0];
    fade = animate({
        window: previous,
        type: Effect.Opacity,
        curve: QEasingCurve.InCubic,
        duration: 2000,
        from: 1.0,
        to: 0.0
    })[0];
});

effect.animationEnded.connect(function (window, id) {
    if (window === outgoing && id === translation) clearSlide();
});
effects.windowClosed.connect(function (window) {
    if (window === outgoing) clearSlide();
});
