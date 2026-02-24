/**
 * NeonScribe — Speak Page (TXT/SRT/VTT → MP3)
 */

window.initSpeakPage = function () {
    const NS = window.NeonScribe;
    let selectedFile = '';
    let isRunning = false;
    let _currentJobId = null;

    function _fmtTime(s) {
        const m = Math.floor(s / 60), sec = s % 60;
        return m > 0 ? `${m}m ${sec}s` : `${sec}s`;
    }

    const page = document.getElementById('page-speak');
    if (!page) return;

    const fileDisplay = page.querySelector('.file-picker-display');
    const pickBtn = page.querySelector('.pick-file-btn');
    const modelSel = page.querySelector('#speak-model');
    const voiceSel = page.querySelector('#speak-voice');
    const startBtn = page.querySelector('#speak-start');
    const cancelBtn = page.querySelector('#speak-cancel');
    const progressContainer = page.querySelector('.progress-container');
    const progressFill = page.querySelector('.progress-fill');
    const progressStage = page.querySelector('.progress-stage');
    const progressPercent = page.querySelector('.progress-percent');
    const logViewer = page.querySelector('.log-viewer');

    // Result viewer elements
    const resultPanel = page.querySelector('#speak-result');
    const resultAudio = page.querySelector('#speak-result-audio');
    const resultInfo = page.querySelector('#speak-result-info');
    const saveBtn = page.querySelector('#speak-save');

    // ── Populate models ─────────────────────────────────────────
    async function loadModels() {
        try {
            const models = await NS.api.get_models();
            modelSel.innerHTML = '';
            models.filter(m => m.model_type === 'tts').forEach(m => {
                const opt = document.createElement('option');
                opt.value = m.id;
                opt.textContent = m.name + (m.recommended_8gb ? ' (Recommended)' : '');
                modelSel.appendChild(opt);
            });

            const cfg = await NS.api.get_config();
            if (cfg.default_tts_model) {
                modelSel.value = cfg.default_tts_model;
            }

            loadVoices();
        } catch (e) {
            console.error('Failed to load TTS models:', e);
        }
    }

    async function loadVoices() {
        const modelId = modelSel.value;
        if (!modelId) return;
        try {
            const voices = await NS.api.get_model_voices(modelId);
            voiceSel.innerHTML = '';
            if (voices.length === 0) {
                voiceSel.innerHTML = '<option value="">Default Voice</option>';
            } else {
                voices.forEach(v => {
                    const opt = document.createElement('option');
                    opt.value = v.id;
                    opt.textContent = v.name;
                    voiceSel.appendChild(opt);
                });
            }
        } catch (e) {
            voiceSel.innerHTML = '<option value="">Default Voice</option>';
        }
    }

    modelSel.addEventListener('change', loadVoices);

    // ── File picker ─────────────────────────────────────────────
    pickBtn.addEventListener('click', async () => {
        const path = await NS.api.pick_file(['txt', 'srt', 'vtt']);
        if (path) {
            selectedFile = path;
            fileDisplay.textContent = path.split(/[/\\]/).pop();
            fileDisplay.classList.add('has-file');
        }
    });

    // ── Start synthesis ─────────────────────────────────────────
    startBtn.addEventListener('click', async () => {
        if (!selectedFile) {
            NS.toast('Please select a text file first.', 'error');
            return;
        }
        if (isRunning) return;

        const modelId = modelSel.value;
        const voiceId = voiceSel.value;

        const options = {};
        page.querySelectorAll('[data-option]').forEach(el => {
            const key = el.dataset.option;
            if (el.type === 'checkbox') options[key] = el.checked;
            else if (el.type === 'number' || el.type === 'range') options[key] = parseFloat(el.value);
            else options[key] = el.value;
        });

        // Hide previous result
        resultPanel.style.display = 'none';
        resultAudio.src = '';
        resultInfo.textContent = '';

        try {
            const result = await NS.api.start_synthesis(selectedFile, modelId, voiceId, JSON.stringify(options));
            if (result.ok) {
                isRunning = true;
                startBtn.disabled = true;
                cancelBtn.style.display = 'inline-flex';
                progressContainer.style.display = 'block';
                logViewer.textContent = '';
                _currentJobId = result.jobId;
                _lastLogStage = '';
                _lastLogPct = -10;
                _jobStartTime = 0;
                NS.toast('Synthesis started', 'success');
            } else {
                NS.toast(result.error || 'Failed to start', 'error');
            }
        } catch (e) {
            NS.toast('Error: ' + e.message, 'error');
        }
    });

    // ── Cancel ──────────────────────────────────────────────────
    cancelBtn.addEventListener('click', async () => {
        if (_currentJobId) {
            await NS.api.cancel_job(_currentJobId);
        }
    });

    // ── Progress ────────────────────────────────────────────────
    let _lastLogStage = '';
    let _lastLogPct = -10;
    let _jobStartTime = 0;

    NS.on('job:progress', async (data) => {
        if (data.jobId !== _currentJobId) return;

        const pct = Math.round(data.percent);
        progressFill.style.width = pct + '%';
        progressPercent.textContent = pct + '%';

        // Show elapsed time in stage label
        if (_jobStartTime === 0 && pct > 0) _jobStartTime = Date.now();
        let stageLabel = data.stage;
        if (_jobStartTime > 0 && pct > 0 && pct < 100) {
            const elapsed = Math.round((Date.now() - _jobStartTime) / 1000);
            const elStr = _fmtTime(elapsed);
            stageLabel = `${data.stage}  [${elStr}]`;
        }
        progressStage.textContent = stageLabel;

        // Smart logging: show distinct stages + periodic synthesis progress
        if (logViewer) {
            const baseStage = data.stage.replace(/[\d.]+%?/g, '').replace(/\(ETA[^)]*\)/g, '').trim();
            const isSynthesizing = baseStage.includes('Synthesizing');
            const pctDelta = pct - _lastLogPct;

            if (baseStage !== _lastLogStage || (isSynthesizing && pctDelta >= 8)) {
                _lastLogStage = baseStage;
                _lastLogPct = pct;
                logViewer.textContent += data.stage + '\n';
                logViewer.scrollTop = logViewer.scrollHeight;
            }
        }

        if (data.percent >= 100 || data.stage === 'Complete') {
            isRunning = false;
            startBtn.disabled = false;
            cancelBtn.style.display = 'none';
            NS.toast('Synthesis complete!', 'success');

            // Fetch audio data URL and display player
            try {
                const dataUrl = await NS.api.get_audio_data_url(_currentJobId);
                if (dataUrl) {
                    resultAudio.src = dataUrl;
                    resultInfo.textContent = 'Audio ready for playback. Click "Save As..." to save to disk.';
                    resultPanel.style.display = 'block';
                }
            } catch (e) {
                console.error('Failed to load audio:', e);
            }
        } else if (data.stage === 'Failed' || data.stage === 'Cancelled') {
            isRunning = false;
            startBtn.disabled = false;
            cancelBtn.style.display = 'none';
            NS.toast('Synthesis ' + data.stage.toLowerCase(), data.stage === 'Failed' ? 'error' : 'info');
        }
    });

    // ── Save As ─────────────────────────────────────────────────
    saveBtn.addEventListener('click', async () => {
        if (!_currentJobId) return;
        try {
            const res = await NS.api.save_result(_currentJobId);
            if (res.ok) {
                NS.toast('Saved to ' + res.path.split(/[/\\]/).pop(), 'success');
            } else if (res.error === 'Cancelled') {
                // User cancelled — do nothing
            } else {
                NS.toast(res.error || 'Save failed', 'error');
            }
        } catch (e) {
            NS.toast('Save error: ' + e.message, 'error');
        }
    });

    // ── Speed slider label ──────────────────────────────────────
    const speedSlider = page.querySelector('#speak-speed');
    const speedLabel = page.querySelector('#speak-speed-val');
    if (speedSlider && speedLabel) {
        speedSlider.addEventListener('input', () => {
            speedLabel.textContent = parseFloat(speedSlider.value).toFixed(1) + 'x';
        });
    }

    // Init
    loadModels();
    cancelBtn.style.display = 'none';
    progressContainer.style.display = 'none';
    resultPanel.style.display = 'none';
};
