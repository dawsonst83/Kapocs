(() => {
    if (window.kapocsWideMessenger) return;
    if (!["www.facebook.com", "facebook.com", "www.messenger.com", "messenger.com"].includes(location.hostname)) return;
    window.kapocsWideMessenger = true;

    const inboxLink = 'a[href*="/messages/t/"], a[href*="/messages/e2ee/t/"], a[href^="/t/"]';
    const wideAttribute = "data-kapocs-messenger-wide";
    const style = document.createElement("style");
    style.textContent = `
        [${wideAttribute}] {
            box-sizing: border-box !important;
            max-width: none !important;
            width: 100% !important;
            align-self: stretch !important;
        }
    `;
    document.head.append(style);

    let widened;
    let pending = false;
    function fitInbox() {
        pending = false;
        const isInbox = location.pathname.startsWith("/messages") || location.hostname.endsWith("messenger.com");
        if (!isInbox) {
            widened?.removeAttribute(wideAttribute);
            widened = null;
            return;
        }
        if (widened?.isConnected) return;

        const link = document.querySelector(inboxLink);
        const viewport = document.documentElement.clientWidth;
        if (!link || viewport < 1100) return;

        for (let box = link.parentElement; box && box !== document.body; box = box.parentElement) {
            if (box.closest('[role="dialog"]')) continue;
            const rect = box.getBoundingClientRect();
            const parent = box.parentElement.getBoundingClientRect();
            const leftGap = rect.left - parent.left;
            const rightGap = parent.right - rect.right;
            if (rect.height < innerHeight * 0.55 || rect.width < viewport * 0.45) continue;
            if (parent.width < viewport * 0.88 || Math.min(leftGap, rightGap) < 40) continue;
            if (Math.abs(leftGap - rightGap) > 24) continue;
            widened = box;
            widened.setAttribute(wideAttribute, "");
            break;
        }
    }

    function scheduleFit() {
        if (pending) return;
        pending = true;
        requestAnimationFrame(fitInbox);
    }

    new MutationObserver(scheduleFit).observe(document.body, {subtree: true, childList: true});
    window.addEventListener("resize", scheduleFit);
    scheduleFit();
})();
