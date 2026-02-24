/**
 * NeonScribe — History Page
 */

window.initHistoryPage = function () {
    const NS = window.NeonScribe;
    const page = document.getElementById('page-history');
    if (!page) return;

    const tbody = page.querySelector('#history-tbody');
    const clearBtn = page.querySelector('#history-clear');
    const emptyState = page.querySelector('.empty-state');

    async function loadHistory() {
        try {
            const records = await NS.api.get_history();
            renderHistory(records);
        } catch (e) {
            console.error('Failed to load history:', e);
        }
    }

    function renderHistory(records) {
        tbody.innerHTML = '';

        if (records.length === 0) {
            emptyState.style.display = 'block';
            return;
        }
        emptyState.style.display = 'none';

        records.forEach(r => {
            const tr = document.createElement('tr');
            const inputName = (r.input_path || '').split(/[/\\]/).pop() || '—';
            const statusColor = r.status === 'completed' ? 'var(--status-success)'
                : r.status === 'failed' ? 'var(--status-error)'
                : 'var(--text-muted)';

            const date = r.created_at ? new Date(r.created_at).toLocaleString() : '—';

            tr.innerHTML = `
                <td title="${r.input_path || ''}">${inputName}</td>
                <td>${(r.output_format || r.job_type || '').toUpperCase()}</td>
                <td>${r.model_id || '—'}</td>
                <td><span class="history-status" style="color:${statusColor}">${r.status || '—'}</span></td>
                <td>${date}</td>
                <td>
                    <div style="display:flex;gap:6px;">
                        ${r.output_path ? `<button class="btn btn-ghost btn-sm open-btn" data-path="${r.output_path}" title="Open output folder">Open</button>` : ''}
                        <button class="btn btn-ghost btn-sm rerun-btn" data-record='${JSON.stringify(r).replace(/'/g, "&#39;")}' title="Re-run this job">Re-run</button>
                    </div>
                </td>
            `;

            tbody.appendChild(tr);
        });

        // Bind buttons
        tbody.querySelectorAll('.open-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                NS.api.open_folder(btn.dataset.path);
            });
        });

        tbody.querySelectorAll('.rerun-btn').forEach(btn => {
            btn.addEventListener('click', async () => {
                try {
                    const record = JSON.parse(btn.dataset.record);
                    const result = await NS.api.rerun_job(JSON.stringify(record));
                    if (result.ok) {
                        NS.toast('Job re-queued', 'success');
                    } else {
                        NS.toast(result.error || 'Failed', 'error');
                    }
                } catch (e) {
                    NS.toast('Error: ' + e.message, 'error');
                }
            });
        });
    }

    // Clear history
    clearBtn.addEventListener('click', () => {
        showModal('Clear History', 'Delete all job history? This cannot be undone.', async () => {
            await NS.api.clear_history();
            loadHistory();
            NS.toast('History cleared', 'success');
        });
    });

    // Init
    loadHistory();

    NS.on('tab:change', (tab) => {
        if (tab === 'history') loadHistory();
    });

    // Refresh on job completion
    NS.on('job:progress', (data) => {
        if (data.stage === 'Complete' || data.stage === 'Failed' || data.stage === 'Cancelled') {
            setTimeout(loadHistory, 500);
        }
    });
};
