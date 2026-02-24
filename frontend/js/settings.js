/**
 * NeonScribe — Settings Page
 */

window.initSettingsPage = function () {
    const NS = window.NeonScribe;
    const page = document.getElementById('page-settings');
    if (!page) return;

    const outputDirDisplay = page.querySelector('#settings-output-dir');
    const outputDirBtn = page.querySelector('#settings-output-dir-btn');
    const ffmpegDisplay = page.querySelector('#settings-ffmpeg-path');
    const ffmpegBtn = page.querySelector('#settings-ffmpeg-btn');
    const ffmpegStatus = page.querySelector('#settings-ffmpeg-status');
    const deviceSel = page.querySelector('#settings-device');
    const precisionSel = page.querySelector('#settings-precision');
    const beamSizeInput = page.querySelector('#settings-beam-size');
    const batchSizeInput = page.querySelector('#settings-batch-size');
    const resetBtn = page.querySelector('#settings-reset');

    async function loadSettings() {
        try {
            const cfg = await NS.api.get_config();
            outputDirDisplay.textContent = cfg.output_dir || '(default)';
            ffmpegDisplay.textContent = cfg.ffmpeg_path || '(auto-detect)';
            if (beamSizeInput) beamSizeInput.value = cfg.default_beam_size || 5;
            if (batchSizeInput) batchSizeInput.value = cfg.default_batch_size || 16;

            // Populate GPU devices
            const gpu = await NS.api.get_gpu_info();
            deviceSel.innerHTML = '';
            if (gpu.available) {
                gpu.devices.forEach(d => {
                    const opt = document.createElement('option');
                    opt.value = d.id;
                    if (d.id === 'mps') {
                        const mem = d.vram_gb > 0 ? ` (${d.vram_gb} GB unified)` : '';
                        opt.textContent = `MPS — ${d.name}${mem}`;
                    } else {
                        opt.textContent = `${d.id} — ${d.name} (${d.vram_gb} GB)`;
                    }
                    deviceSel.appendChild(opt);
                });
            }
            const cpuOpt = document.createElement('option');
            cpuOpt.value = 'cpu';
            cpuOpt.textContent = 'CPU (Compat Mode — Slower)';
            deviceSel.appendChild(cpuOpt);

            // Set device to config value, fall back to first available
            const defaultDev = cfg.default_device || 'cpu';
            deviceSel.value = defaultDev;
            // If the configured device isn't in the list, select the first option
            if (deviceSel.value !== defaultDev && deviceSel.options.length > 0) {
                deviceSel.value = deviceSel.options[0].value;
            }

            precisionSel.value = cfg.default_precision || 'fp32';

            // FFmpeg status
            const ff = await NS.api.get_ffmpeg_status();
            if (ff.available) {
                ffmpegStatus.textContent = ff.version || 'Found';
                ffmpegStatus.style.color = 'var(--status-success)';
            } else {
                ffmpegStatus.textContent = 'Not found — install FFmpeg and add to PATH';
                ffmpegStatus.style.color = 'var(--status-error)';
            }
        } catch (e) {
            console.error('Failed to load settings:', e);
        }
    }

    async function saveSettings() {
        const cfg = await NS.api.get_config();
        cfg.default_device = deviceSel.value;
        cfg.default_precision = precisionSel.value;
        if (beamSizeInput) cfg.default_beam_size = parseInt(beamSizeInput.value) || 5;
        if (batchSizeInput) cfg.default_batch_size = parseInt(batchSizeInput.value) || 16;
        await NS.api.save_config(JSON.stringify(cfg));
        NS.toast('Settings saved', 'success');
    }

    // Auto-save on change
    [deviceSel, precisionSel, beamSizeInput, batchSizeInput].forEach(el => {
        if (el) el.addEventListener('change', saveSettings);
    });

    // Output dir picker
    outputDirBtn.addEventListener('click', async () => {
        const path = await NS.api.pick_folder();
        if (path) {
            outputDirDisplay.textContent = path;
            const cfg = await NS.api.get_config();
            cfg.output_dir = path;
            await NS.api.save_config(JSON.stringify(cfg));
            NS.toast('Output folder updated', 'success');
        }
    });

    // FFmpeg path picker
    ffmpegBtn.addEventListener('click', async () => {
        const path = await NS.api.pick_file(['exe']);
        if (path) {
            ffmpegDisplay.textContent = path;
            const cfg = await NS.api.get_config();
            cfg.ffmpeg_path = path;
            await NS.api.save_config(JSON.stringify(cfg));
            loadSettings(); // Refresh status
        }
    });

    // Reset
    resetBtn.addEventListener('click', () => {
        showModal('Reset Settings', 'Restore all settings to defaults?', async () => {
            await NS.api.save_config(JSON.stringify({}));
            loadSettings();
            NS.toast('Settings reset to defaults', 'success');
        });
    });

    // Init
    loadSettings();

    NS.on('tab:change', (tab) => {
        if (tab === 'settings') loadSettings();
    });
};
