/**
 * NeonScribe — Transcribe Page (Audio → TXT/SRT/VTT)
 */

window.initTranscribePage = function () {
    const NS = window.NeonScribe;
    let selectedFile = '';
    let isRunning = false;

    function _fmtTime(s) {
        const m = Math.floor(s / 60), sec = s % 60;
        return m > 0 ? `${m}m ${sec}s` : `${sec}s`;
    }

    const page = document.getElementById('page-transcribe');
    if (!page) return;

    const fileDisplay = page.querySelector('.file-picker-display');
    const pickBtn = page.querySelector('.pick-file-btn');
    const formatSel = page.querySelector('#transcribe-format');
    const modelSel = page.querySelector('#transcribe-model');
    const langSel = page.querySelector('#transcribe-lang');
    const startBtn = page.querySelector('#transcribe-start');
    const cancelBtn = page.querySelector('#transcribe-cancel');
    const progressContainer = page.querySelector('.progress-container');
    const progressFill = page.querySelector('.progress-fill');
    const progressStage = page.querySelector('.progress-stage');
    const progressPercent = page.querySelector('.progress-percent');
    const logViewer = page.querySelector('.log-viewer');

    // Result viewer elements
    const resultPanel = page.querySelector('#transcribe-result');
    const resultText = page.querySelector('#transcribe-result-text');
    const copyBtn = page.querySelector('#transcribe-copy');
    const saveBtn = page.querySelector('#transcribe-save');

    // ── Populate models ─────────────────────────────────────────
    async function loadModels() {
        try {
            const models = await NS.api.get_models();
            modelSel.innerHTML = '';
            models.filter(m => m.model_type === 'asr').forEach(m => {
                const opt = document.createElement('option');
                opt.value = m.id;
                opt.textContent = m.name + (m.recommended_8gb ? ' (Recommended)' : '');
                modelSel.appendChild(opt);
            });

            // Set default from config
            const cfg = await NS.api.get_config();
            if (cfg.default_asr_model) {
                modelSel.value = cfg.default_asr_model;
            }

            loadLanguages();
        } catch (e) {
            console.error('Failed to load models:', e);
        }
    }

    async function loadLanguages() {
        const modelId = modelSel.value;
        if (!modelId) return;
        try {
            const langs = await NS.api.get_model_languages(modelId);
            langSel.innerHTML = '';
            langs.forEach(l => {
                const opt = document.createElement('option');
                opt.value = l;
                opt.textContent = l === 'auto' ? 'Auto-detect' : l.toUpperCase();
                langSel.appendChild(opt);
            });
        } catch (e) {
            langSel.innerHTML = '<option value="auto">Auto-detect</option>';
        }
    }

    modelSel.addEventListener('change', loadLanguages);

    // ── File picker ─────────────────────────────────────────────
    pickBtn.addEventListener('click', async () => {
        const path = await NS.api.pick_file(['mp3', 'mp4', 'wav', 'm4a', 'ogg', 'flac', 'wma', 'webm', 'mkv', 'avi']);
        if (path) {
            selectedFile = path;
            fileDisplay.textContent = path.split(/[/\\]/).pop();
            fileDisplay.classList.add('has-file');
        }
    });

    // ── Start transcription ─────────────────────────────────────
    startBtn.addEventListener('click', async () => {
        if (!selectedFile) {
            NS.toast('Please select an audio file first.', 'error');
            return;
        }
        if (isRunning) return;

        const modelId = modelSel.value;
        const format = formatSel.value;
        const language = langSel.value;

        // Gather advanced options
        const options = {};
        page.querySelectorAll('[data-option]').forEach(el => {
            const key = el.dataset.option;
            if (el.type === 'checkbox') options[key] = el.checked;
            else if (el.type === 'number' || el.type === 'range') options[key] = parseFloat(el.value);
            else options[key] = el.value;
        });

        // Hide previous result
        resultPanel.style.display = 'none';
        resultText.textContent = '';

        try {
            const result = await NS.api.start_transcription(selectedFile, format, modelId, language, JSON.stringify(options));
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
                NS.toast('Transcription started', 'success');
            } else {
                NS.toast(result.error || 'Failed to start', 'error');
            }
        } catch (e) {
            NS.toast('Error: ' + e.message, 'error');
        }
    });

    // ── Cancel ──────────────────────────────────────────────────
    let _currentJobId = null;

    cancelBtn.addEventListener('click', async () => {
        if (_currentJobId) {
            await NS.api.cancel_job(_currentJobId);
            NS.toast('Cancelling...', 'info');
        }
    });

    // ── Progress updates ────────────────────────────────────────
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

        // Smart logging: show distinct stages + periodic transcription progress
        if (logViewer) {
            const baseStage = data.stage.replace(/[\d.]+%?/g, '').replace(/\(ETA[^)]*\)/g, '').trim();
            const isTranscribing = baseStage.includes('Transcribing');
            const pctDelta = pct - _lastLogPct;

            // Log if: new stage type, OR transcription progressed by ≥10%
            if (baseStage !== _lastLogStage || (isTranscribing && pctDelta >= 8)) {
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
            NS.toast('Transcription complete!', 'success');

            // Fetch and display the result
            try {
                const res = await NS.api.get_job_result(_currentJobId);
                if (res.ok && res.result_text) {
                    resultText.textContent = res.result_text;
                    resultPanel.style.display = 'block';
                }
            } catch (e) {
                console.error('Failed to fetch result:', e);
            }
        } else if (data.stage === 'Failed' || data.stage === 'Cancelled') {
            isRunning = false;
            startBtn.disabled = false;
            cancelBtn.style.display = 'none';
            NS.toast('Transcription ' + data.stage.toLowerCase(), data.stage === 'Failed' ? 'error' : 'info');
        }
    });

    // ── Copy result to clipboard ────────────────────────────────
    copyBtn.addEventListener('click', () => {
        const text = resultText.textContent;
        if (!text) return;

        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).then(() => {
                NS.toast('Copied to clipboard', 'success');
            }).catch(() => {
                _fallbackCopy(text);
            });
        } else {
            _fallbackCopy(text);
        }
    });

    function _fallbackCopy(text) {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        ta.select();
        try {
            document.execCommand('copy');
            NS.toast('Copied to clipboard', 'success');
        } catch (e) {
            NS.toast('Copy failed', 'error');
        }
        document.body.removeChild(ta);
    }

    // ── Save As ─────────────────────────────────────────────────
    saveBtn.addEventListener('click', async () => {
        if (!_currentJobId) return;
        try {
            const res = await NS.api.save_result(_currentJobId);
            if (res.ok) {
                NS.toast('Saved to ' + res.path.split(/[/\\]/).pop(), 'success');
            } else if (res.error === 'Cancelled') {
                // User cancelled the dialog — do nothing
            } else {
                NS.toast(res.error || 'Save failed', 'error');
            }
        } catch (e) {
            NS.toast('Save error: ' + e.message, 'error');
        }
    });

    // ── Advanced options toggle ──────────────────────────────────
    const advToggle = page.querySelector('.collapsible-header');
    if (advToggle) {
        advToggle.addEventListener('click', () => {
            advToggle.closest('.collapsible').classList.toggle('open');
        });
    }

    // Init
    loadModels();
    cancelBtn.style.display = 'none';
    progressContainer.style.display = 'none';
    resultPanel.style.display = 'none';
};
