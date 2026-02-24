/**
 * NeonScribe — Main App: Tab routing, keyboard shortcuts, init.
 */

(function () {
    const NS = window.NeonScribe;
    const TABS = ['transcribe', 'speak', 'models', 'settings', 'history'];
    let currentTab = 'transcribe';

    // ── Tab Routing ─────────────────────────────────────────────

    function switchTab(tabId) {
        if (!TABS.includes(tabId)) return;
        currentTab = tabId;

        // Update nav
        document.querySelectorAll('.nav-item').forEach(el => {
            el.classList.toggle('active', el.dataset.tab === tabId);
        });

        // Update pages
        document.querySelectorAll('.page').forEach(el => {
            el.classList.toggle('active', el.id === 'page-' + tabId);
        });

        // Update hash without triggering hashchange
        history.replaceState(null, '', '#' + tabId);

        NS.emit('tab:change', tabId);
    }

    function initRouting() {
        // Nav clicks
        document.querySelectorAll('.nav-item').forEach(el => {
            el.addEventListener('click', () => switchTab(el.dataset.tab));
        });

        // Initial tab from hash
        const hash = location.hash.replace('#', '');
        if (TABS.includes(hash)) {
            switchTab(hash);
        } else {
            switchTab('transcribe');
        }
    }

    // ── Keyboard Shortcuts ──────────────────────────────────────

    function initShortcuts() {
        document.addEventListener('keydown', (e) => {
            // Ctrl+1-5 for tabs
            if (e.ctrlKey && !e.shiftKey && !e.altKey) {
                const num = parseInt(e.key);
                if (num >= 1 && num <= 5) {
                    e.preventDefault();
                    switchTab(TABS[num - 1]);
                }
            }

            // Escape: cancel current action / close modal
            if (e.key === 'Escape') {
                NS.emit('action:cancel', {});
                closeModal();
            }
        });
    }

    // ── Toast System ────────────────────────────────────────────

    function initToasts() {
        const container = document.getElementById('toast-container');

        NS.on('toast', (data) => {
            const toast = document.createElement('div');
            toast.className = `toast ${data.type || 'info'}`;
            toast.textContent = data.message;
            container.appendChild(toast);

            setTimeout(() => {
                toast.classList.add('removing');
                setTimeout(() => toast.remove(), 300);
            }, 4000);
        });
    }

    // ── Modal System ────────────────────────────────────────────

    window.showModal = function (title, body, onConfirm) {
        const overlay = document.getElementById('modal-overlay');
        overlay.querySelector('.modal-title').textContent = title;
        overlay.querySelector('.modal-body').textContent = body;
        overlay.classList.remove('hidden');

        const confirmBtn = overlay.querySelector('.modal-confirm');
        const cancelBtn = overlay.querySelector('.modal-cancel');

        const cleanup = () => {
            overlay.classList.add('hidden');
            confirmBtn.replaceWith(confirmBtn.cloneNode(true));
            cancelBtn.replaceWith(cancelBtn.cloneNode(true));
        };

        overlay.querySelector('.modal-confirm').addEventListener('click', () => {
            cleanup();
            if (onConfirm) onConfirm();
        }, { once: true });

        overlay.querySelector('.modal-cancel').addEventListener('click', cleanup, { once: true });
    };

    function closeModal() {
        document.getElementById('modal-overlay')?.classList.add('hidden');
    }

    // ── Status Bar ──────────────────────────────────────────────

    async function updateStatusBar() {
        try {
            const gpu = await NS.api.get_gpu_info();
            const gpuEl = document.getElementById('status-gpu');
            const dotEl = document.getElementById('status-gpu-dot');
            if (gpu.available && gpu.devices.length > 0) {
                const dev = gpu.devices[0];
                if (dev.id === 'mps') {
                    const mem = dev.vram_gb > 0 ? ` (${dev.vram_gb} GB unified)` : '';
                    gpuEl.textContent = `${dev.name}${mem}`;
                } else {
                    gpuEl.textContent = `${dev.name} (${dev.vram_gb} GB)`;
                }
                dotEl.className = 'statusbar-dot';
            } else {
                gpuEl.textContent = 'No GPU detected';
                dotEl.className = 'statusbar-dot inactive';
            }

            const ffmpeg = await NS.api.get_ffmpeg_status();
            const ffEl = document.getElementById('status-ffmpeg');
            const ffDot = document.getElementById('status-ffmpeg-dot');
            if (ffmpeg.available) {
                ffEl.textContent = 'FFmpeg OK';
                ffDot.className = 'statusbar-dot';
            } else {
                ffEl.textContent = 'FFmpeg not found';
                ffDot.className = 'statusbar-dot inactive';
            }
        } catch (e) {
            // Backend not ready yet
        }
    }

    // ── Job Progress Listener ───────────────────────────────────

    function initProgressListener() {
        NS.on('job:progress', (data) => {
            const jobEl = document.getElementById('status-job');
            if (data.percent >= 100 || data.stage === 'Complete' || data.stage === 'Failed' || data.stage === 'Cancelled') {
                jobEl.textContent = '';
            } else {
                jobEl.textContent = `${data.stage} (${Math.round(data.percent)}%)`;
            }
        });
    }

    // ── Init ────────────────────────────────────────────────────

    let _pagesInitialized = false;

    function initPages() {
        if (_pagesInitialized) return;
        _pagesInitialized = true;
        console.log('[NeonScribe] Initializing pages...');
        updateStatusBar();
        if (window.initTranscribePage) window.initTranscribePage();
        if (window.initSpeakPage) window.initSpeakPage();
        if (window.initModelsPage) window.initModelsPage();
        if (window.initSettingsPage) window.initSettingsPage();
        if (window.initHistoryPage) window.initHistoryPage();
    }

    function init() {
        initRouting();
        initShortcuts();
        initToasts();
        initProgressListener();

        // Wait for backend:ready event
        NS.on('backend:ready', () => {
            console.log('[NeonScribe] backend:ready received');
            initPages();
        });

        // Fallback: poll until backend is actually ready (registry loaded)
        let pollCount = 0;
        const pollInterval = setInterval(async () => {
            pollCount++;
            if (_pagesInitialized) {
                clearInterval(pollInterval);
                return;
            }
            try {
                if (window.pywebview && window.pywebview.api) {
                    const models = await window.pywebview.api.get_models();
                    if (models && models.length > 0) {
                        console.log('[NeonScribe] Backend ready via poll, found', models.length, 'models');
                        clearInterval(pollInterval);
                        initPages();
                    }
                }
            } catch (e) {
                // Not ready yet
            }
            if (pollCount > 30) {
                console.warn('[NeonScribe] Timeout waiting for backend, initializing anyway');
                clearInterval(pollInterval);
                initPages();
            }
        }, 500);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
