"use strict";

const container = document.getElementById("terminal");
const terminal = new Terminal({
    fontFamily: "monospace",
    fontSize: 13,
    cursorBlink: true,
    scrollback: 3000,
    theme: {
        background: "#351329",
        foreground: "#fff4f5",
        cursor: "#fff4f5",
        selectionBackground: "#8f536d"
    },
    linkHandler: { activate: () => {} }
});
const fit = new FitAddon.FitAddon();
terminal.loadAddon(fit);
terminal.open(container);

new QWebChannel(qt.webChannelTransport, (channel) => {
    const bridge = channel.objects.session;
    bridge.output.connect((chunk) => {
        terminal.write(Uint8Array.from(atob(chunk), (character) => character.charCodeAt(0)));
    });
    bridge.paste.connect((text) => terminal.paste(text));
    bridge.reset_view.connect(() => {
        terminal.reset();
        terminal.focus();
    });
    terminal.onData((data) => bridge.input(data));
    terminal.onBinary((data) => bridge.binary_input(btoa(data)));
    terminal.onResize(({ cols, rows }) => bridge.resize(cols, rows));
    terminal.attachCustomKeyEventHandler((event) => {
        if (!event.ctrlKey || !event.shiftKey || !["c", "v"].includes(event.key.toLowerCase())) {
            return true;
        }
        if (event.type === "keydown" && !event.repeat) {
            if (event.key.toLowerCase() === "c") {
                bridge.copy(terminal.getSelection());
            } else {
                bridge.request_paste();
            }
        }
        return false;
    });
    new ResizeObserver(() => fit.fit()).observe(container);
    fit.fit();
    bridge.ready(terminal.cols, terminal.rows);
    terminal.focus();
});
