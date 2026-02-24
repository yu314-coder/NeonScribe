/**
 * NeonScribe — Models Page (Model Manager)
 */

window.initModelsPage = function () {
    const NS = window.NeonScribe;
    const page = document.getElementById('page-models');
    if (!page) return;

    const asrGrid = page.querySelector('#asr-model-grid');
    const ttsGrid = page.querySelector('#tts-model-grid');

    async function loadModels() {
        try {
            const models = await NS.api.get_models();
            renderModelGrid(asrGrid, models.filter(m => m.model_type === 'asr'));
            renderModelGrid(ttsGrid, models.filter(m => m.model_type === 'tts'));
        } catch (e) {
            console.error('Failed to load models:', e);
        }
    }

    function renderModelGrid(container, models) {
        container.innerHTML = '';
        models.forEach(m => {
            const card = document.createElement('div');
            card.className = 'model-card hover-lift';
            card.id = 'model-card-' + m.id;

            const installedBadge = m.is_installed
                ? '<span class="badge badge-installed">Installed</span>'
                : '<span class="badge badge-not-installed">Not Installed</span>';

            const recommendedBadge = m.recommended_8gb
                ? '<span class="badge badge-recommended">8GB Recommended</span>'
                : '';

            const gpuBadge = m.gpu_accelerated
                ? '<span class="badge badge-gpu">GPU</span>'
                : '';

            const diskUsage = m.disk_usage > 0 ? NS.formatBytes(m.disk_usage) : '--';

            const downloadBtn = m.is_installed
                ? `<button class="btn btn-danger btn-sm uninstall-btn" data-model="${m.id}">Uninstall</button>`
                : `<button class="btn btn-primary btn-sm install-btn" data-model="${m.id}">Download</button>`;

            const setDefaultBtn = m.is_installed
                ? `<button class="btn btn-secondary btn-sm default-btn" data-model="${m.id}" data-type="${m.model_type}">Set Default</button>`
                : '';

            card.innerHTML = `
                <div class="model-card-header">
                    <div class="model-name">${m.name}</div>
                    <div class="model-badges">
                        ${installedBadge}
                        ${recommendedBadge}
                        ${gpuBadge}
                    </div>
                </div>
                <div class="model-desc">${m.description}</div>
                <div class="model-meta">
                    <span class="model-meta-item">VRAM: ~${m.vram_estimate_gb} GB</span>
                    <span class="model-meta-item">Disk: ${m.disk_size_mb > 0 ? m.disk_size_mb + ' MB' : '--'}</span>
                    <span class="model-meta-item">Used: ${diskUsage}</span>
                    <span class="model-meta-item">${m.license}</span>
                </div>
                <div class="model-download-progress" id="dl-progress-${m.id}" style="display:none;">
                    <div class="progress-bar"><div class="progress-fill" style="width:0%"></div></div>
                    <div class="progress-stage" style="font-size:11px;color:var(--text-muted);margin-top:4px;"></div>
                </div>
                <div class="model-actions">
                    ${downloadBtn}
                    ${setDefaultBtn}
                </div>
            `;

            container.appendChild(card);
        });

        // Bind install/uninstall buttons
        container.querySelectorAll('.install-btn').forEach(btn => {
            btn.addEventListener('click', async () => {
                const modelId = btn.dataset.model;
                btn.disabled = true;
                btn.innerHTML = '<span class="spinner spinner-sm"></span> Downloading...';
                const progressEl = document.getElementById('dl-progress-' + modelId);
                if (progressEl) progressEl.style.display = 'block';

                const result = await NS.api.install_model(modelId);
                if (!result.ok) {
                    NS.toast(result.error || 'Install failed', 'error');
                    btn.disabled = false;
                    btn.textContent = 'Download';
                }
            });
        });

        container.querySelectorAll('.uninstall-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const modelId = btn.dataset.model;
                showModal('Uninstall Model', 'Remove all downloaded files for this model?', async () => {
                    const result = await NS.api.uninstall_model(modelId);
                    if (result.ok) {
                        NS.toast('Model uninstalled', 'success');
                        loadModels();
                    } else {
                        NS.toast(result.error || 'Uninstall failed', 'error');
                    }
                });
            });
        });

        container.querySelectorAll('.default-btn').forEach(btn => {
            btn.addEventListener('click', async () => {
                const modelId = btn.dataset.model;
                const modelType = btn.dataset.type;
                const key = modelType === 'asr' ? 'default_asr_model' : 'default_tts_model';
                const cfg = await NS.api.get_config();
                cfg[key] = modelId;
                await NS.api.save_config(JSON.stringify(cfg));
                NS.toast('Default model updated', 'success');
            });
        });
    }

    // ── Download progress listener ──────────────────────────────
    NS.on('download:progress', (data) => {
        const progressEl = document.getElementById('dl-progress-' + data.modelId);
        if (!progressEl) return;

        const fill = progressEl.querySelector('.progress-fill');
        const stage = progressEl.querySelector('.progress-stage');

        if (data.percent < 0) {
            // Error
            stage.textContent = data.stage;
            stage.style.color = 'var(--status-error)';
            return;
        }

        fill.style.width = data.percent + '%';
        stage.textContent = data.stage;

        if (data.percent >= 100) {
            setTimeout(() => loadModels(), 500);
        }
    });

    // Init
    loadModels();

    // Refresh when tab becomes active
    NS.on('tab:change', (tab) => {
        if (tab === 'models') loadModels();
    });
};
