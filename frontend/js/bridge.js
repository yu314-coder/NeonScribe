/**
 * NeonScribe — pywebview Bridge + Event Bus
 * Wraps window.pywebview.api and provides event system for progress updates.
 */

window.NeonScribe = window.NeonScribe || {};

(function (NS) {
    // ── Event Bus ───────────────────────────────────────────────
    const _listeners = {};

    NS.on = function (event, handler) {
        if (!_listeners[event]) _listeners[event] = [];
        _listeners[event].push(handler);
    };

    NS.off = function (event, handler) {
        if (!_listeners[event]) return;
        _listeners[event] = _listeners[event].filter(h => h !== handler);
    };

    NS.emit = function (event, data) {
        if (!_listeners[event]) return;
        _listeners[event].forEach(h => {
            try { h(data); } catch (e) { console.error('Event handler error:', e); }
        });
    };

    // ── Progress Callbacks (called from Python) ─────────────────
    NS.onProgress = function (data) {
        NS.emit('job:progress', data);
    };

    NS.onDownloadProgress = function (data) {
        NS.emit('download:progress', data);
    };

    NS.onBackendReady = function () {
        NS._backendReady = true;
        NS.emit('backend:ready', {});
    };

    // ── API Wrapper ─────────────────────────────────────────────
    NS._backendReady = false;
    NS._apiReady = false;

    function waitForPywebview() {
        return new Promise((resolve) => {
            if (window.pywebview && window.pywebview.api) {
                resolve();
                return;
            }
            // pywebview fires 'pywebviewready' event
            window.addEventListener('pywebviewready', () => resolve(), { once: true });
        });
    }

    NS.api = new Proxy({}, {
        get: function (_, method) {
            return async function (...args) {
                await waitForPywebview();
                const fn = window.pywebview.api[method];
                if (!fn) {
                    throw new Error(`API method not found: ${method}`);
                }
                try {
                    return await fn(...args);
                } catch (e) {
                    console.error(`API call failed: ${method}`, e);
                    throw e;
                }
            };
        }
    });

    // ── Helpers ─────────────────────────────────────────────────

    NS.toast = function (message, type = 'info') {
        NS.emit('toast', { message, type });
    };

    NS.formatBytes = function (bytes) {
        if (bytes === 0) return '0 B';
        const k = 1024;
        const sizes = ['B', 'KB', 'MB', 'GB'];
        const i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
    };

    NS.formatDuration = function (seconds) {
        const h = Math.floor(seconds / 3600);
        const m = Math.floor((seconds % 3600) / 60);
        const s = Math.floor(seconds % 60);
        if (h > 0) return `${h}h ${m}m ${s}s`;
        if (m > 0) return `${m}m ${s}s`;
        return `${s}s`;
    };

})(window.NeonScribe);
