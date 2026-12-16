/**
 * BiBot — Interactive Client Application
 * Zero Data Leakage Architecture (Client-Side Rendering & Filtering)
 */

(function () {
  'use strict';

  // 1. Session Initialization
  let sessionId = sessionStorage.getItem('bibot_sid');
  if (!sessionId) {
    sessionId = 's_' + Math.random().toString(36).substring(2, 10);
    sessionStorage.setItem('bibot_sid', sessionId);
  }

  let currentState = null;
  let isSending = false;
  let activeFilters = { region: [], outlet: [], product: [], contract: [] };

  // DOM Elements
  const chatMessages = document.getElementById('chat-messages');
  const chatForm = document.getElementById('chat-form');
  const chatInput = document.getElementById('chat-input');
  const btnSend = document.getElementById('btn-send');
  const btnUndo = document.getElementById('btn-undo');
  const btnRedo = document.getElementById('btn-redo');
  const btnNewChat = document.getElementById('btn-new-chat');
  const demoChipsContainer = document.getElementById('demo-chips');

  const canvasEmpty = document.getElementById('canvas-empty');
  const dashboardContent = document.getElementById('dashboard-content');
  const canvasMetaHeader = document.getElementById('dashboard-meta-header');
  const canvasDashTitle = document.getElementById('canvas-dash-title');
  const canvasDashPeriod = document.getElementById('canvas-dash-period');

  const kpiGrid = document.getElementById('kpi-grid');
  const narrativeBox = document.getElementById('narrative-box');
  const narrativeBody = document.getElementById('narrative-body');

  const btnClearFilters = document.getElementById('btn-clear-filters');
  const sliceSwitchers = document.getElementById('slice-switchers');
  const granularitySwitchers = document.getElementById('granularity-switchers');
  const metricSwitchers = document.getElementById('metric-switchers');
  const viewSwitchers = document.getElementById('view-switchers');

  // Burger Menu Elements
  const btnBurgerMenu = document.getElementById('btn-burger-menu');
  const burgerDrawer = document.getElementById('burger-drawer');
  const burgerBackdrop = document.getElementById('burger-backdrop');
  const btnCloseBurger = document.getElementById('btn-close-burger');

  const btnBurgerDashboards = document.getElementById('btn-burger-dashboards');
  const btnBurgerUpload = document.getElementById('btn-burger-upload');
  const btnBurgerAudit = document.getElementById('btn-burger-audit');
  const btnBurgerTech = document.getElementById('btn-burger-tech');

  // Modals & Export
  const btnOpenTech = document.getElementById('btn-open-tech') || btnBurgerTech;
  const modalTech = document.getElementById('modal-tech');
  const btnCloseTech = document.getElementById('btn-close-tech');

  const btnOpenDashboards = document.getElementById('btn-open-dashboards') || btnBurgerDashboards;
  const modalDashboards = document.getElementById('modal-dashboards');
  const btnCloseDashboards = document.getElementById('btn-close-dashboards');
  const dashboardsList = document.getElementById('dashboards-list');
  const dashboardsSearch = document.getElementById('dashboards-search');
  const dashboardsCount = document.getElementById('dashboards-count');

  const btnOpenAudit = document.getElementById('btn-open-audit') || btnBurgerAudit;
  const modalAudit = document.getElementById('modal-audit');
  const btnCloseAudit = document.getElementById('btn-close-audit');
  const auditTbody = document.getElementById('audit-tbody');

  // Upload Modal Elements
  const modalUploadData = document.getElementById('modal-upload-data');
  const btnCloseUpload = document.getElementById('btn-close-upload');
  const uploadDropzone = document.getElementById('upload-dropzone');
  const uploadFileInput = document.getElementById('upload-file-input');
  const btnSelectFile = document.getElementById('btn-select-file');
  const uploadSelectedFile = document.getElementById('upload-selected-file');
  const uploadFileName = document.getElementById('upload-file-name');
  const uploadFileSize = document.getElementById('upload-file-size');
  const uploadTableName = document.getElementById('upload-table-name');
  const btnSubmitUpload = document.getElementById('btn-submit-upload');
  const uploadResultBox = document.getElementById('upload-result-box');
  const uploadSuccessText = document.getElementById('upload-success-text');
  const uploadMetaGrid = document.getElementById('upload-meta-grid');
  const btnAnalyzeUploaded = document.getElementById('btn-analyze-uploaded');
  let currentUploadedTable = null;
  let selectedUploadFile = null;

  const btnExportMenu = document.getElementById('btn-export-menu');
  const exportDropdown = document.getElementById('export-dropdown');
  const tableRowsBadge = document.getElementById('table-rows-badge');

  // Multi-select selections store
  const filterSelections = { region: new Set(), outlet: new Set(), product: new Set(), contract: new Set() };
  const filterSelectAllActive = { region: false, outlet: false, product: false, contract: false };

  // AI Model Selection Store (multi-model router)
  const DEFAULT_MODEL = 'deepseek/deepseek-chat';
  let currentActiveModel = localStorage.getItem('bibot_model') || DEFAULT_MODEL;
  let modelsList = [];
  let healthMap = {};
  let healthLoading = false;
  const btnModelPicker = document.getElementById('btn-model-picker');
  const modelDropdownMenu = document.getElementById('model-dropdown-menu');
  const headerModelName = document.getElementById('header-model-name');
  const headerModelDot = document.getElementById('header-model-dot');
  const headerModelPing = document.getElementById('header-model-ping');
  const burgerModelSelect = document.getElementById('burger-model-select');

  const STATUS_LABELS = { online: 'Работает', fallback: 'Fallback', offline: 'Офлайн-контур', unknown: 'Не проверена' };

  function modelById(id) {
    return modelsList.find((x) => x.id === id) || { id, name: id, provider_label: '', group: '' };
  }

  function modelStatus(id) {
    const h = healthMap[id];
    if (!h) return { status: 'unknown', latency_ms: null };
    return h;
  }

  function pingText(h) {
    return h && h.latency_ms != null && h.status === 'online' ? `${h.latency_ms} мс` : '';
  }

  function renderModelMenu() {
    if (!modelDropdownMenu) return;
    const groups = [];
    modelsList.forEach((mdl) => {
      let g = groups.find((x) => x.name === mdl.group);
      if (!g) { g = { name: mdl.group, items: [] }; groups.push(g); }
      g.items.push(mdl);
    });
    let html = `<div class="model-menu-head"><span>Мультимодельный роутер</span><button type="button" class="btn-check-models" id="btn-check-models" ${healthLoading ? 'disabled' : ''}>${healthLoading ? 'Проверка…' : 'Проверить модели'}</button></div>`;
    groups.forEach((g) => {
      html += `<div class="model-group-title">${escapeHtml(g.name)}</div>`;
      g.items.forEach((mdl) => {
        const h = modelStatus(mdl.id);
        const ping = pingText(h);
        const fb = h.status === 'fallback' && h.fallback_to ? `<div class="model-opt-fb">${h.detail ? escapeHtml(h.detail) + ' · ' : ''}автопереключение → ${escapeHtml(h.fallback_to)}</div>` : '';
        html += `
          <div class="model-opt ${mdl.id === currentActiveModel ? 'selected' : ''}" data-model="${escapeHtml(mdl.id)}">
            <div class="model-opt-title">
              <span class="model-opt-name"><span class="st-dot st-${h.status}" title="${STATUS_LABELS[h.status]}"></span>${escapeHtml(mdl.name)}</span>
              <span class="model-opt-meta"><span class="model-provider">${escapeHtml(mdl.provider_label)}</span>${ping ? `<span class="model-latency">${ping}</span>` : ''}</span>
            </div>
            <div class="model-opt-desc">${escapeHtml(mdl.desc || '')}</div>
            ${fb}
          </div>`;
      });
    });
    modelDropdownMenu.innerHTML = html;

    if (burgerModelSelect) {
      let sel = '';
      groups.forEach((g) => {
        sel += `<optgroup label="${escapeHtml(g.name)}">` + g.items.map((mdl) => `<option value="${escapeHtml(mdl.id)}">${escapeHtml(mdl.name)}</option>`).join('') + '</optgroup>';
      });
      burgerModelSelect.innerHTML = sel;
      burgerModelSelect.value = currentActiveModel;
    }
  }

  function updateModelUI(modelId) {
    currentActiveModel = modelId;
    localStorage.setItem('bibot_model', modelId);
    const mdl = modelById(modelId);
    const h = modelStatus(modelId);
    if (headerModelName) headerModelName.innerText = mdl.name;
    if (headerModelDot) headerModelDot.className = `model-dot st-${h.status}`;
    if (headerModelPing) headerModelPing.innerText = pingText(h);
    if (btnModelPicker) {
      btnModelPicker.title = `${mdl.name} · ${STATUS_LABELS[h.status]}` + (h.status === 'fallback' && h.fallback_to ? ` → ${h.fallback_to}` : '');
    }
    renderModelMenu();
  }

  async function selectModel(chosen) {
    updateModelUI(chosen);
    try {
      await fetchApi('/api/models/select', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model: chosen }),
      });
    } catch (err) {
      console.warn('Model selection notification error', err);
    }
  }

  async function loadModelHealth(force = false) {
    healthLoading = true;
    renderModelMenu();
    try {
      const data = await fetchApi(`/api/models/health${force ? '?refresh=true' : ''}`);
      healthMap = {};
      (data.models || []).forEach((x) => { healthMap[x.id] = x; });
      if (force) {
        const online = (data.models || []).filter((x) => x.status === 'online').length;
        showToast(`Проверка завершена: онлайн ${online} из ${(data.models || []).length - 1} внешних моделей`, online ? 'success' : 'info');
      }
    } catch (e) {
      console.warn('Model health check failed', e);
    }
    healthLoading = false;
    updateModelUI(currentActiveModel);
  }

  async function loadModels() {
    try {
      const data = await fetchApi('/api/models');
      modelsList = data.models || [];
    } catch (e) {
      modelsList = [];
    }
    if (!modelsList.some((x) => x.id === currentActiveModel)) currentActiveModel = DEFAULT_MODEL;
    updateModelUI(currentActiveModel);
    loadModelHealth(false);
  }

  // ================= Init =================
  async function init() {
    await loadModels();
    setupEventListeners();
    await loadDemoPrompts();
    await refreshDashboardsCount();
    await fetchSessionState();
  }

  // ================= Event Listeners =================
  function setupEventListeners() {
    // Chat submit
    chatForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const text = chatInput.value.trim();
      if (text && !isSending) {
        sendMessage(text);
      }
    });

    chatInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        chatForm.dispatchEvent(new Event('submit'));
      }
    });

    chatInput.addEventListener('input', () => {
      chatInput.style.height = 'auto';
      chatInput.style.height = Math.min(chatInput.scrollHeight, 120) + 'px';
    });

    // Undo / Redo
    btnUndo.addEventListener('click', async () => {
      try {
        const res = await fetchApi(`/api/session/${sessionId}/undo`, { method: 'POST' });
        if (res.state) renderState(res.state);
        showToast('Действие отменено', 'info');
      } catch (err) {
        showToast('Нечего отменять', 'error');
      }
    });

    btnRedo.addEventListener('click', async () => {
      try {
        const res = await fetchApi(`/api/session/${sessionId}/redo`, { method: 'POST' });
        if (res.state) renderState(res.state);
        showToast('Действие повторено', 'info');
      } catch (err) {
        showToast('Нечего повторять', 'error');
      }
    });

    const btnResetEmptyPeriod = document.getElementById('btn-reset-empty-period');
    if (btnResetEmptyPeriod) {
      btnResetEmptyPeriod.addEventListener('click', () => {
        sendMessage('Собери дашборд по продажам: план-факт по регионам и торговым точкам за последний год');
      });
    }

    btnNewChat.addEventListener('click', () => {
      sessionStorage.removeItem('bibot_sid');
      window.location.reload();
    });

    // Tabs
    document.querySelectorAll('.tab-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.tab-btn').forEach((b) => b.classList.remove('active'));
        document.querySelectorAll('.tab-pane').forEach((p) => p.classList.remove('active'));
        btn.classList.add('active');
        const tabId = btn.getAttribute('data-tab');
        const target = document.getElementById(tabId);
        if (target) target.classList.add('active');
      });
    });

    // Export Dropdown
    btnExportMenu.addEventListener('click', (e) => {
      e.stopPropagation();
      btnExportMenu.parentElement.classList.toggle('show');
    });

    document.addEventListener('click', () => {
      document.querySelectorAll('.dropdown').forEach((d) => d.classList.remove('show'));
    });

    exportDropdown.querySelectorAll('a').forEach((link) => {
      link.addEventListener('click', (e) => {
        e.preventDefault();
        const fmt = link.getAttribute('data-export');
        window.open(`/api/session/${sessionId}/export/${fmt}`, '_blank');
      });
    });

    // Model Switching (Header popover)
    if (btnModelPicker && modelDropdownMenu) {
      btnModelPicker.addEventListener('click', (e) => {
        e.stopPropagation();
        modelDropdownMenu.classList.toggle('show');
      });

      modelDropdownMenu.addEventListener('click', async (e) => {
        e.stopPropagation();
        if (e.target.closest('#btn-check-models')) {
          await loadModelHealth(true);
          return;
        }
        const opt = e.target.closest('.model-opt');
        if (!opt) return;
        modelDropdownMenu.classList.remove('show');
        await selectModel(opt.getAttribute('data-model'));
      });

      document.addEventListener('click', (e) => {
        if (!e.target.closest('.model-picker-wrap')) {
          modelDropdownMenu.classList.remove('show');
        }
      });
    }

    // Model Switching (Burger Drawer select)
    if (burgerModelSelect) {
      burgerModelSelect.addEventListener('change', async () => {
        await selectModel(burgerModelSelect.value);
      });
    }

    // Burger Drawer toggle
    function openBurgerDrawer() {
      if (burgerDrawer) burgerDrawer.classList.add('open');
      if (burgerBackdrop) burgerBackdrop.classList.add('show');
    }
    function closeBurgerDrawer() {
      if (burgerDrawer) burgerDrawer.classList.remove('open');
      if (burgerBackdrop) burgerBackdrop.classList.remove('show');
    }
    if (btnBurgerMenu) btnBurgerMenu.addEventListener('click', openBurgerDrawer);
    if (btnCloseBurger) btnCloseBurger.addEventListener('click', closeBurgerDrawer);
    if (burgerBackdrop) burgerBackdrop.addEventListener('click', closeBurgerDrawer);

    if (btnBurgerDashboards) {
      btnBurgerDashboards.addEventListener('click', () => {
        closeBurgerDrawer();
        openDashboardsModal();
      });
    }
    if (btnBurgerUpload) {
      btnBurgerUpload.addEventListener('click', () => {
        closeBurgerDrawer();
        openUploadModal();
      });
    }
    if (btnBurgerAudit) {
      btnBurgerAudit.addEventListener('click', () => {
        closeBurgerDrawer();
        openAuditModal();
      });
    }
    if (btnBurgerTech) {
      btnBurgerTech.addEventListener('click', () => {
        closeBurgerDrawer();
        if (modalTech) modalTech.classList.add('show');
      });
    }

    // Modals
    if (btnOpenDashboards) btnOpenDashboards.addEventListener('click', openDashboardsModal);
    if (btnCloseDashboards) btnCloseDashboards.addEventListener('click', () => modalDashboards.classList.remove('show'));

    if (dashboardsSearch) {
      dashboardsSearch.addEventListener('input', (e) => {
        dashboardsFilterQuery = e.target.value.trim();
        renderDashboardsFiltered();
      });
    }
    const btnSortDashDate = document.getElementById('btn-sort-dash-date');
    const btnSortDashName = document.getElementById('btn-sort-dash-name');
    if (btnSortDashDate) {
      btnSortDashDate.addEventListener('click', () => {
        dashboardsSortMode = 'date';
        btnSortDashDate.classList.add('active');
        if (btnSortDashName) btnSortDashName.classList.remove('active');
        renderDashboardsFiltered();
      });
    }
    if (btnSortDashName) {
      btnSortDashName.addEventListener('click', () => {
        dashboardsSortMode = 'name';
        btnSortDashName.classList.add('active');
        if (btnSortDashDate) btnSortDashDate.classList.remove('active');
        renderDashboardsFiltered();
      });
    }

    if (btnOpenAudit) btnOpenAudit.addEventListener('click', openAuditModal);
    if (btnCloseAudit) btnCloseAudit.addEventListener('click', () => modalAudit.classList.remove('show'));

    if (btnOpenTech && modalTech) {
      btnOpenTech.addEventListener('click', () => modalTech.classList.add('show'));
    }
    if (btnCloseTech && modalTech) {
      btnCloseTech.addEventListener('click', () => modalTech.classList.remove('show'));
    }
    if (btnCloseUpload && modalUploadData) {
      btnCloseUpload.addEventListener('click', () => modalUploadData.classList.remove('show'));
    }

    // Close modals when clicking backdrop
    [modalDashboards, modalAudit, modalTech, modalUploadData].forEach((m) => {
      if (m) {
        m.addEventListener('click', (e) => {
          if (e.target === m) m.classList.remove('show');
        });
      }
    });

    // Upload Data Modal Logic
    function openUploadModal() {
      if (!modalUploadData) return;
      modalUploadData.classList.add('show');
      selectedUploadFile = null;
      currentUploadedTable = null;
      if (uploadFileInput) uploadFileInput.value = '';
      if (uploadSelectedFile) uploadSelectedFile.style.display = 'none';
      if (uploadResultBox) uploadResultBox.style.display = 'none';
      if (uploadDropzone) uploadDropzone.style.display = 'block';
    }

    function handleFileSelected(file) {
      if (!file.name.toLowerCase().endsWith('.csv') && !file.name.toLowerCase().endsWith('.txt')) {
        alert('Пожалуйста, выберите файл в формате CSV.');
        return;
      }
      selectedUploadFile = file;
      if (uploadFileName) uploadFileName.innerText = file.name;
      if (uploadFileSize) uploadFileSize.innerText = (file.size / 1024).toFixed(1) + ' KB';
      const cleanName = file.name.replace(/\.[^/.]+$/, '').replace(/[^a-zA-Z0-9_]/g, '_').toLowerCase();
      if (uploadTableName) uploadTableName.value = cleanName || 'custom_dataset';
      if (uploadDropzone) uploadDropzone.style.display = 'none';
      if (uploadSelectedFile) uploadSelectedFile.style.display = 'block';
    }

    if (btnSelectFile && uploadFileInput) {
      btnSelectFile.addEventListener('click', (e) => {
        e.stopPropagation();
        uploadFileInput.click();
      });
    }
    if (uploadDropzone && uploadFileInput) {
      uploadDropzone.addEventListener('click', (e) => {
        if (e.target !== btnSelectFile) uploadFileInput.click();
      });
      uploadDropzone.addEventListener('dragover', (e) => {
        e.preventDefault();
        uploadDropzone.classList.add('dragover');
      });
      uploadDropzone.addEventListener('dragleave', () => {
        uploadDropzone.classList.remove('dragover');
      });
      uploadDropzone.addEventListener('drop', (e) => {
        e.preventDefault();
        uploadDropzone.classList.remove('dragover');
        if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
          handleFileSelected(e.dataTransfer.files[0]);
        }
      });
    }
    if (uploadFileInput) {
      uploadFileInput.addEventListener('change', () => {
        if (uploadFileInput.files && uploadFileInput.files.length > 0) {
          handleFileSelected(uploadFileInput.files[0]);
        }
      });
    }

    if (btnSubmitUpload) {
      btnSubmitUpload.addEventListener('click', async () => {
        if (!selectedUploadFile) return;
        btnSubmitUpload.disabled = true;
        btnSubmitUpload.innerText = 'Загрузка в DuckDB...';
        try {
          const formData = new FormData();
          formData.append('file', selectedUploadFile);
          formData.append('custom_name', (uploadTableName ? uploadTableName.value.trim() : ''));

          const res = await fetch('/api/data/upload', {
            method: 'POST',
            body: formData,
          });
          const data = await res.json();
          if (!res.ok || data.status !== 'ok') {
            throw new Error(data.detail || 'Ошибка загрузки');
          }

          currentUploadedTable = data.table_name;
          if (uploadSelectedFile) uploadSelectedFile.style.display = 'none';
          if (uploadResultBox) uploadResultBox.style.display = 'block';
          if (uploadSuccessText) {
            uploadSuccessText.innerText = `Таблица «${data.table_name}» (${Number(data.row_count).toLocaleString('ru-RU')} строк) готова к анализу!`;
          }
          if (uploadMetaGrid) {
            uploadMetaGrid.innerHTML = (data.columns || []).map((col) => `
              <div class="col-pill">
                <strong>${escapeHtml(col.name)}</strong>
                <span class="col-type">${escapeHtml(col.type)}</span>
              </div>
            `).join('');
          }

          appendBotMessage(`
            <div class="msg-hint">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#E05A2B" stroke-width="2" style="display:inline-block;vertical-align:text-bottom;margin-right:4px;"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
              Подключена новая таблица: <strong>«${escapeHtml(data.table_name)}»</strong> (${Number(data.row_count).toLocaleString('ru-RU')} строк, ${data.columns.length} колонок).
            </div>
          `);
        } catch (err) {
          alert('Ошибка при загрузке данных: ' + err.message);
        } finally {
          btnSubmitUpload.disabled = false;
          btnSubmitUpload.innerText = 'Загрузить в систему';
        }
      });
    }

    if (btnAnalyzeUploaded) {
      btnAnalyzeUploaded.addEventListener('click', () => {
        if (!currentUploadedTable) return;
        if (modalUploadData) modalUploadData.classList.remove('show');
        sendMessage(`Покажи структуру и данные таблицы ${currentUploadedTable}`);
      });
    }

    // Close multi-select menus when clicking outside
    document.addEventListener('click', (e) => {
      const clickedBox = e.target.closest('.ms-box');
      document.querySelectorAll('.ms-box').forEach((box) => {
        if (box !== clickedBox) box.classList.remove('open');
      });
      if (clickedBox && e.target.closest('.ms-btn')) {
        clickedBox.classList.toggle('open');
        const searchInput = clickedBox.querySelector('.ms-search-input');
        if (clickedBox.classList.contains('open') && searchInput) {
          setTimeout(() => searchInput.focus(), 60);
        }
      }
    });

    // Clear all filters (BUG-11)
    async function resetAllFilters() {
      ['region', 'outlet', 'product', 'contract'].forEach((d) => {
        activeFilters[d] = [];
        filterSelections[d].clear();
        filterSelectAllActive[d] = false;
        const msBox = document.getElementById('ms-' + d);
        if (msBox) {
          const labelEl = msBox.querySelector('.ms-selected-text');
          const defaultTitles = { region: 'Все регионы', outlet: 'Все торговые точки', product: 'Все продукты', contract: 'Все договоры' };
          if (labelEl) labelEl.innerText = defaultTitles[d] || 'Все';
          const searchInput = msBox.querySelector('.ms-search-input');
          if (searchInput) searchInput.value = '';
          msBox.querySelectorAll('.ms-checkbox').forEach((chk) => {
            chk.checked = false;
          });
        }
      });
      if (typeof ClientDataEngine !== 'undefined') {
        ClientDataEngine.applyInstantKPIs(activeFilters);
      }
      renderActiveFilterChips();
      await updateControls({ clear_filters: ['*'] });
    }
    window.resetAllFilters = resetAllFilters;

    btnClearFilters.addEventListener('click', resetAllFilters);

    // Slice Switchers (Pills)
    sliceSwitchers.querySelectorAll('.pill').forEach((pill) => {
      pill.addEventListener('click', async () => {
        sliceSwitchers.querySelectorAll('.pill').forEach((p) => p.classList.remove('active'));
        pill.classList.add('active');
        const slice = pill.getAttribute('data-slice');
        await updateControls({ slice: slice });
      });
    });

    // Metric Switchers (Pills)
    if (metricSwitchers) {
      metricSwitchers.querySelectorAll('.pill').forEach((pill) => {
        pill.addEventListener('click', async () => {
          metricSwitchers.querySelectorAll('.pill').forEach((p) => p.classList.remove('active'));
          pill.classList.add('active');
          const metric = pill.getAttribute('data-metric');
          await updateControls({ metric: metric });
        });
      });
    }

    // Granularity Switchers
    granularitySwitchers.querySelectorAll('.pill').forEach((pill) => {
      pill.addEventListener('click', async () => {
        granularitySwitchers.querySelectorAll('.pill').forEach((p) => p.classList.remove('active'));
        pill.classList.add('active');
        const gran = pill.getAttribute('data-gran');
        await updateControls({ granularity: gran });
      });
    });

    // View Switchers (Pills)
    if (viewSwitchers) {
      viewSwitchers.querySelectorAll('.pill').forEach((pill) => {
        pill.addEventListener('click', async () => {
          viewSwitchers.querySelectorAll('.pill').forEach((p) => p.classList.remove('active'));
          pill.classList.add('active');
          const view = pill.getAttribute('data-view');
          await updateControls({ view: view });
        });
      });
    }

    // Chart Snapshot as PNG Button (1-click export)
    document.querySelectorAll('[data-snapshot]').forEach((btn) => {
      btn.onclick = async () => {
        const slot = btn.getAttribute('data-snapshot');
        const targetDiv = document.getElementById(`chart-slot-${slot}`);
        const titleEl = document.getElementById(`chart-slot-${slot}-title`);
        const filename = (titleEl ? titleEl.innerText : `chart_${slot}`).toLowerCase().replace(/[^a-zа-я0-9]/gi, '_');
        if (targetDiv && window.Plotly && targetDiv.data) {
          try {
            await Plotly.downloadImage(targetDiv, {
              format: 'png',
              width: 1200,
              height: 700,
              filename: filename || `chart_${slot}`,
            });
          } catch (e) {
            console.error('Snapshot error:', e);
          }
        }
      };
    });

    // Chart 4 Heatmap toggle button
    const btnToggleHeatmap = document.querySelector('[data-toggle-heatmap="4"]');
    if (btnToggleHeatmap) {
      btnToggleHeatmap.onclick = () => {
        const chart4 = (currentState?.charts || []).find((c) => c.slot === 4);
        if (chart4 && chart4.type === 'heatmap') {
          sendMessage('Покажи график динамики выполнения плана как линейный тренд');
        } else {
          sendMessage('Покажи матрицу выполнения плана по регионам');
        }
      };
    }

    // Chart Tools: Expand to Fullscreen (BUG-09) and Remove
    document.querySelectorAll('[data-expand]').forEach((btn) => {
      btn.onclick = () => {
        const slot = btn.getAttribute('data-expand');
        const card = document.getElementById(`chart-slot-${slot}-card`);
        if (card) {
          const isFull = card.classList.toggle('fullscreen-chart-card');
          btn.innerHTML = isFull
            ? '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="4 14 10 14 10 20"/><polyline points="20 10 14 10 14 4"/><line x1="14" y1="10" x2="21" y2="3"/><line x1="3" y1="21" x2="10" y2="14"/></svg>'
            : '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/></svg>';
          btn.title = isFull ? 'Свернуть' : 'Развернуть на весь экран';
          const targetDiv = document.getElementById(`chart-slot-${slot}`);
          if (targetDiv && window.Plotly && targetDiv.data) {
            setTimeout(() => Plotly.Plots.resize(targetDiv), 100);
          }
        }
      };
    });

    // Close fullscreen chart on Esc
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        const fullCard = document.querySelector('.chart-wrapper.fullscreen-chart-card');
        if (fullCard) {
          fullCard.classList.remove('fullscreen-chart-card');
          const chartDiv = fullCard.querySelector('.chart-plotly');
          if (chartDiv && window.Plotly) setTimeout(() => Plotly.Plots.resize(chartDiv), 100);
        }
      }
    });

    document.querySelectorAll('[data-remove]').forEach((btn) => {
      btn.onclick = () => {
        const slot = btn.getAttribute('data-remove');
        const card = document.getElementById(`chart-slot-${slot}-card`);
        if (card) card.style.display = 'none';
        showToast(`График ${slot} удален с холста`, 'info');
        sendMessage(`Убери ${slot} график`);
      };
    });

    // ResizeObserver on .chart-wrapper for smooth live dragging in 2D (horizontal & vertical)
    if (window.ResizeObserver) {
      let rAF = null;
      const resizeObserver = new ResizeObserver((entries) => {
        if (rAF) cancelAnimationFrame(rAF);
        rAF = requestAnimationFrame(() => {
          for (let entry of entries) {
            const chartDiv = entry.target.querySelector('.chart-plotly');
            if (chartDiv && window.Plotly && chartDiv.data) {
              try { Plotly.Plots.resize(chartDiv); } catch (e) {}
            }
          }
        });
      });
      document.querySelectorAll('.chart-wrapper').forEach((el) => resizeObserver.observe(el));
    }

    // Dashboards search filter in modal
    dashboardsSearch.addEventListener('input', () => {
      const q = dashboardsSearch.value.trim().toLowerCase();
      document.querySelectorAll('.dashboard-card-item').forEach((item) => {
        const text = item.innerText.toLowerCase();
        item.style.display = text.includes(q) ? 'flex' : 'none';
      });
    });

    // CSV table export button
    const btnCsvTable = document.getElementById('btn-export-table-csv');
    if (btnCsvTable) {
      btnCsvTable.addEventListener('click', () => {
        window.open(`/api/session/${sessionId}/export/csv`, '_blank');
      });
    }

    // Quick search input for table (NEW-07)
    const tableQuickSearch = document.getElementById('table-quick-search');
    const tableSearchClear = document.getElementById('btn-table-search-clear');
    if (tableQuickSearch) {
      tableQuickSearch.addEventListener('input', (e) => {
        tableSearchQuery = e.target.value.trim();
        tableCurrentPage = 1;
        if (tableSearchClear) {
          tableSearchClear.style.display = tableSearchQuery ? 'block' : 'none';
        }
        if (currentTableData) renderTable(currentTableData);
      });
    }
    if (tableSearchClear) {
      tableSearchClear.addEventListener('click', () => {
        if (tableQuickSearch) tableQuickSearch.value = '';
        tableSearchQuery = '';
        tableSearchClear.style.display = 'none';
        tableCurrentPage = 1;
        if (currentTableData) renderTable(currentTableData);
        if (tableQuickSearch) tableQuickSearch.focus();
      });
    }
  }

  // ================= API Calls =================
  async function fetchApi(url, options = {}) {
    try {
      const res = await fetch(url, options);
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(err.detail || 'Ошибка сервера');
      }
      return await res.json();
    } catch (e) {
      console.error('API Error:', e);
      throw e;
    }
  }

  async function fetchSessionState() {
    try {
      const state = await fetchApi(`/api/session/${sessionId}/state`);
      renderState(state);
    } catch (e) {
      console.log('No active session state yet');
    }
  }

  async function sendMessage(text) {
    isSending = true;
    chatInput.value = '';
    chatInput.style.height = 'auto';
    btnSend.disabled = true;

    // Append User Bubble
    appendUserMessage(text);

    // Append Bot Thinking Placeholder
    const thinkingId = 'thinking_' + Date.now();
    appendBotMessage(thinkingTraceHtml(), thinkingId);
    const traceTimer = animateTrace(thinkingId);

    try {
      const data = await fetchApi('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId, message: text, model: currentActiveModel }),
      });

      // Remove thinking indicator
      const thinkingEl = document.getElementById(thinkingId);
      if (thinkingEl) thinkingEl.remove();

      // Process Bot Response
      handleChatResponse(data);

      // Render updated UI state
      if (data.state) {
        renderState(data.state);
      }

      await refreshDashboardsCount();
    } catch (err) {
      const thinkingEl = document.getElementById(thinkingId);
      if (thinkingEl) {
        thinkingEl.innerHTML = `<span style="color:var(--danger);display:inline-flex;align-items:center;gap:6px;"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg> Ошибка: ${escapeHtml(err.message)}</span>`;
      }
    } finally {
      clearInterval(traceTimer);
      isSending = false;
      btnSend.disabled = false;
      chatInput.focus();
    }
  }

  let controlsDebounceTimer = null;
  let activeControlsReqId = 0;

  function debouncedUpdateControls(delta, delay = 260) {
    clearTimeout(controlsDebounceTimer);
    controlsDebounceTimer = setTimeout(() => {
      updateControls(delta);
    }, delay);
  }

  // ================= Toast Notifications =================
  function showToast(message, type = 'info') {
    let container = document.getElementById('toast-container');
    if (!container) {
      container = document.createElement('div');
      container.id = 'toast-container';
      container.className = 'toast-container';
      document.body.appendChild(container);
    }
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    const iconSvg = type === 'success'
      ? '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>'
      : (type === 'error'
        ? '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>'
        : '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>');
    toast.innerHTML = `
      <span class="toast-icon">${iconSvg}</span>
      <span class="toast-msg">${escapeHtml(message)}</span>
      <button class="toast-close">✕</button>
    `;
    toast.querySelector('.toast-close').onclick = () => toast.remove();
    container.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(10px) scale(0.95)';
      setTimeout(() => toast.remove(), 260);
    }, 3800);
  }

  async function updateControls(delta) {
    const reqId = ++activeControlsReqId;
    try {
      const res = await fetchApi(`/api/session/${sessionId}/controls`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(delta),
      });
      if (reqId !== activeControlsReqId) return;
      if (res.events && res.events.some((ev) => ev.type === 'error')) {
        const errEv = res.events.find((ev) => ev.type === 'error');
        showToast(errEv.message || 'Ошибка применения фильтров', 'error');
      }
      if (res.state) {
        if (!res.state.has_dashboard && currentState && currentState.has_dashboard) {
          console.warn('Retaining active dashboard state on control update');
        } else {
          renderState(res.state, true);
        }
      }
    } catch (e) {
      console.error('Failed to update controls', e);
      showToast('Ошибка сети при обновлении дашборда', 'error');
    }
  }

  // ================= Chat Rendering =================
  function appendUserMessage(text) {
    const msg = document.createElement('div');
    msg.className = 'message message-user';
    msg.innerHTML = `<div class="msg-content">${escapeHtml(text)}</div>`;
    chatMessages.appendChild(msg);
    scrollChatBottom();
  }

  function appendBotMessage(htmlContent, id = null) {
    const msg = document.createElement('div');
    msg.className = 'message message-bot';
    if (id) msg.id = id;
    msg.innerHTML = `
      <div class="msg-avatar">
        <svg width="30" height="30" viewBox="0 0 48 48"><use href="#bibot-logo"/></svg>
      </div>
      <div class="msg-content">${htmlContent}</div>
    `;
    chatMessages.appendChild(msg);
    scrollChatBottom();
  }

  function handleChatResponse(data) {
    let html = `<p>${escapeHtml(data.reply || '')}</p>`;

    // Check for special events
    if (data.events && data.events.length > 0) {
      data.events.forEach((ev) => {
        if (ev.type === 'clarify') {
          html += `
            <div class="msg-clarify-card">
              <div class="clarify-q">${escapeHtml(ev.question)}</div>
              <div class="clarify-options">
                ${ev.options.map((opt) => `<button class="clarify-btn" data-query="${escapeHtml(opt)}">${escapeHtml(opt)}</button>`).join('')}
              </div>
            </div>
          `;
        } else if (ev.type === 'security') {
          html += `
            <div class="msg-security-alert">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="display:inline-block;vertical-align:text-bottom;margin-right:4px;"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg> <strong>Безопасность (Уровень ${ev.level}):</strong> ${escapeHtml(ev.message)}
              <div style="font-size:10px; margin-top:4px; opacity:0.8;">Правило: ${escapeHtml(ev.rule || ev.code)}</div>
            </div>
          `;
        } else if (ev.type === 'saved') {
          html += `<div class="msg-hint"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#1D4ED8" stroke-width="2" style="display:inline-block;vertical-align:text-bottom;margin-right:4px;"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/></svg> Дашборд успешно сохранён как <strong>«${escapeHtml(ev.meta ? ev.meta.title : '')}»</strong> (v${ev.meta ? ev.meta.version || 1 : 1}).</div>`;
        } else if (ev.type === 'renamed') {
          html += `<div class="msg-hint"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#1D4ED8" stroke-width="2" style="display:inline-block;vertical-align:text-bottom;margin-right:4px;"><path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg> Дашборд успешно переименован в <strong>«${escapeHtml(ev.meta ? ev.meta.title : '')}»</strong>.</div>`;
        } else if (ev.type === 'copied') {
          html += `<div class="msg-hint"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#E05A2B" stroke-width="2" style="display:inline-block;vertical-align:text-bottom;margin-right:4px;"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg> Создана копия дашборда: <strong>«${escapeHtml(ev.meta ? ev.meta.title : '')}»</strong>.</div>`;
        } else if (ev.type === 'deleted') {
          html += `<div class="msg-hint"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#EF4444" stroke-width="2" style="display:inline-block;vertical-align:text-bottom;margin-right:4px;"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg> Дашборд <strong>«${escapeHtml(ev.meta ? ev.meta.title : '')}»</strong> удалён.</div>`;
        } else if (ev.type === 'calc') {
          html += `<div class="msg-hint"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#E05A2B" stroke-width="2" style="display:inline-block;vertical-align:text-bottom;margin-right:4px;"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg> Добавлена расчётная колонка <strong>«${escapeHtml(ev.label)}»</strong>.</div>`;
        } else if (ev.type === 'error') {
          html = `
            <div class="msg-error-alert" style="color:#DC2626;background:#FEF2F2;border:1px solid #FCA5A5;padding:10px 14px;border-radius:10px;font-size:13px;display:flex;align-items:center;gap:8px;margin-top:2px;">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="flex-shrink:0;"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>
              <span>${escapeHtml(ev.message || 'Ошибка выполнения')}</span>
            </div>
          `;
        } else if (ev.type === 'dashboards') {
          const items = ev.items || [];
          if (items.length > 0) {
            html += `
              <div class="msg-dashboards-card">
                <div style="font-weight:600;margin-bottom:8px;font-size:13px;color:#1E293B;">${ev.query ? `Найдено дашбордов по запросу «${escapeHtml(ev.query)}» (${items.length}):` : `Ваши сохранённые дашборды (${items.length}):`}</div>
                <div style="display:flex;flex-direction:column;gap:6px;">
                  ${items.map((it) => `
                    <div class="msg-dash-item">
                      <div>
                        <strong style="color:#0F172A;font-size:13px;">${escapeHtml(it.title)}</strong>
                        <div style="font-size:11px;color:#64748B;">v${it.version || 1} • ${new Date(it.updated_at).toLocaleDateString('ru-RU')}</div>
                      </div>
                      <button class="btn btn-sm btn-primary" onclick="window.openDashboardById('${escapeHtml(it.id)}')">
                        Открыть
                      </button>
                    </div>
                  `).join('')}
                </div>
              </div>
            `;
          } else {
            html += `
              <div class="msg-hint">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#1D4ED8" stroke-width="2" style="display:inline-block;vertical-align:text-bottom;margin-right:4px;"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/></svg>
                ${ev.query ? `По запросу «${escapeHtml(ev.query)}» сохранённых дашбордов не найдено. Напишите <em>«Собери отчёт по ${escapeHtml(ev.query)}»</em>, чтобы построить его.` : `У вас пока нет сохранённых дашбордов. Напишите <em>«Сохрани дашборд [Название]»</em>, чтобы зафиксировать текущий отчёт.`}
              </div>
            `;
          }
        }
      });
    }

    html += renderTelemetry(data.telemetry);
    appendBotMessage(html);

    // Bind clarify button clicks
    chatMessages.querySelectorAll('.clarify-btn').forEach((btn) => {
      btn.onclick = () => {
        const q = btn.getAttribute('data-query');
        sendMessage(q);
      };
    });
  }

  // ================= Agent Execution Trace & Telemetry =================
  const TRACE_STEPS = [
    { title: 'Анализ схемы', detail: 'Чтение метапаспорта таблиц (без строк данных)' },
    { title: 'Планирование', detail: 'Построение Execution Plan и SQL выбранной моделью' },
    { title: 'AST-валидация и самоисправление', detail: 'Проверка через sqlglot; при ошибке агент перегенерирует запрос' },
    { title: 'Локальное ядро Polars', detail: 'Расчёт метрик и рендер Plotly-графиков' },
  ];

  function traceItemHtml(step, idx, state) {
    const mark = state === 'done' ? '✓' : state === 'error' ? '!' : state === 'active' ? '' : idx + 1;
    return `<li class="trace-step trace-${state}"><span class="trace-mark">${mark}</span><div class="trace-body"><div class="trace-title">${escapeHtml(step.title)}${step.ms ? `<span class="trace-ms">${step.ms} мс</span>` : ''}</div><div class="trace-detail">${escapeHtml(step.detail)}</div></div></li>`;
  }

  function thinkingTraceHtml() {
    return `<div class="agent-trace live" data-active="0"><div class="trace-head">BiBot выполняет задачу…</div><ol class="trace-list">${TRACE_STEPS.map((s, i) => traceItemHtml(s, i, i === 0 ? 'active' : 'pending')).join('')}</ol></div>`;
  }

  function animateTrace(thinkingId) {
    let i = 0;
    const timer = setInterval(() => {
      const el = document.getElementById(thinkingId);
      if (!el) { clearInterval(timer); return; }
      i = Math.min(i + 1, TRACE_STEPS.length - 1);
      const list = el.querySelector('.trace-list');
      if (list) list.innerHTML = TRACE_STEPS.map((s, k) => traceItemHtml(s, k, k < i ? 'done' : k === i ? 'active' : 'pending')).join('');
    }, 900);
    return timer;
  }

  function renderTelemetry(t) {
    if (!t) return '';
    const steps = (t.steps || []).map((s, i) => traceItemHtml(s, i, s.status === 'error' ? 'error' : 'done')).join('');
    const fb = t.fallback_from ? ` | Fallback: ${escapeHtml(t.fallback_from)} → ${escapeHtml(t.model_name)}` : '';
    const cached = t.cached ? ' | Cache' : '';
    const line = `Model: ${escapeHtml(t.model_name)} (${escapeHtml(t.provider)}) | SQL AST: ${escapeHtml(t.sql_ast)} | Polars DAG: ${t.dag_ms} ms | Data sent: ${t.rows_sent} rows${fb}${cached}`;
    return `<details class="agent-trace"><summary>Agent Execution Trace · ${(t.steps || []).length} шага</summary><ol class="trace-list">${steps}</ol></details><div class="telemetry-line">${line}</div>`;
  }

  function scrollChatBottom() {
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  // ================= State & Visual Rendering =================
  function renderState(state, isFromControls = false) {
    currentState = state;
    if (typeof ClientDataEngine !== 'undefined') {
      ClientDataEngine.init(state);
    }

    // Update Undo / Redo buttons (BUG-10)
    btnUndo.disabled = !state.can_undo;
    btnRedo.disabled = !state.can_redo;

    if (!state.has_dashboard) {
      canvasEmpty.style.display = 'flex';
      dashboardContent.style.display = 'none';
      canvasMetaHeader.style.display = 'none';
      tableRowsBadge.innerText = '0';
      return;
    }

    // Show Dashboard
    canvasEmpty.style.display = 'none';
    dashboardContent.style.display = 'flex';
    canvasMetaHeader.style.display = 'flex';
    canvasDashTitle.innerText = state.title || 'Дашборд';
    canvasDashPeriod.innerText = state.period_label || 'Весь период';

    // Graceful Empty Data Alert (BUG-06)
    const emptyDataAlert = document.getElementById('empty-data-alert');
    const emptyDataText = document.getElementById('empty-data-text');
    const isZeroData = Boolean(state.table_preview && state.table_preview.total_rows === 0);
    if (emptyDataAlert) {
      if (isZeroData) {
        emptyDataAlert.style.display = 'flex';
        if (emptyDataText) {
          emptyDataText.innerText = `За ${state.period_label || 'выбранный период'} данных не найдено (0 строк).`;
        }
      } else {
        emptyDataAlert.style.display = 'none';
      }
    }

    // Sync activeFilters & filterSelections from server controls
    const ctrlFilters = (state.controls && state.controls.filters) || {};
    activeFilters = {
      region: ctrlFilters.region ? [...ctrlFilters.region] : [],
      outlet: ctrlFilters.outlet ? [...ctrlFilters.outlet] : [],
      product: ctrlFilters.product ? [...ctrlFilters.product] : [],
      contract: ctrlFilters.contract ? [...ctrlFilters.contract] : [],
    };
    ['region', 'outlet', 'product', 'contract'].forEach((dim) => {
      filterSelections[dim] = new Set(activeFilters[dim]);
      if (activeFilters[dim].length === 0) {
        filterSelectAllActive[dim] = false;
      }
    });

    // 1. Render KPIs
    renderKPIs(state.kpis || []);

    // 2. Render Narrative Summary Box
    if (state.narrative) {
      narrativeBox.style.display = 'flex';
      narrativeBody.innerHTML = state.narrative;
    } else {
      narrativeBox.style.display = 'none';
    }

    // 3. Render Searchable Multi-Select Filters & Switchers
    renderFilters(state.filter_options || {}, activeFilters, isFromControls);
    renderSwitchers(state.controls || {}, state.slice_options || null);

    // 4. Render 4 Plotly Charts (with sync zoom & heatmap)
    renderCharts(state.charts || []);

    // 5. Render Table Preview
    renderTable(state.table_preview);
  }

  function renderKPIs(kpis) {
    kpiGrid.innerHTML = '';
    kpis.forEach((k) => {
      const card = document.createElement('div');
      card.className = 'kpi-card';

      let statusHtml = '';
      if (k.value !== null && k.value !== undefined) {
        if (k.id === 'kpi_exec') {
          const val = Number(k.value);
          const cls = val >= 100 ? 'status-green' : (val >= 90 ? 'status-amber' : 'status-red');
          statusHtml = `<span class="kpi-status-tag ${cls}"><span class="kpi-dot"></span>${val >= 100 ? 'Выполнен' : 'Отставание'}</span>`;
        } else if (k.type === 'dynamics') {
          const val = Number(k.value);
          const cls = val >= 0 ? 'status-green' : 'status-red';
          const arrowSvg = val >= 0
            ? '<svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" style="display:inline-block;vertical-align:middle;margin-right:2px;"><polyline points="18 15 12 9 6 15"/></svg>+'
            : '<svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" style="display:inline-block;vertical-align:middle;margin-right:2px;"><polyline points="6 9 12 15 18 9"/></svg>';
          statusHtml = `<span class="kpi-status-tag ${cls}">${arrowSvg}${Math.abs(val).toFixed(1)}%</span>`;
        }
      }

      const formattedText = (k.text || 'н/д').replace(/ ₽$/, '\u00A0₽').replace(/(\d+)\s+₽/, '$1\u00A0₽');
      card.innerHTML = `
        <div class="kpi-card-label">${escapeHtml(k.label)}</div>
        <div class="kpi-card-value" title="${escapeHtml(k.text || '')}">${escapeHtml(formattedText)}</div>
        ${statusHtml}
      `;
      kpiGrid.appendChild(card);
    });
  }

  // ================= Client-Side In-Memory Engine (<10ms instant response) =================
  const ClientDataEngine = {
    data: null,
    init(state) {
      if (state && state.columns_data) {
        this.data = state.columns_data;
      }
    },
    compute(filters) {
      if (!this.data || !this.data.period) return null;
      const n = this.data.period.length;
      let totalPlan = 0, totalFact = 0, totalDisc = 0;
      const activeOutlets = new Set(), activeClients = new Set();

      const regFilter = filters.region && filters.region.length > 0 ? new Set(filters.region) : null;
      const outFilter = filters.outlet && filters.outlet.length > 0 ? new Set(filters.outlet) : null;
      const prdFilter = filters.product && filters.product.length > 0 ? new Set(filters.product) : null;
      const cntFilter = filters.contract && filters.contract.length > 0 ? new Set(filters.contract) : null;

      for (let i = 0; i < n; i++) {
        if (regFilter && !regFilter.has(this.data.region[i])) continue;
        if (outFilter && !outFilter.has(this.data.outlet[i])) continue;
        if (prdFilter && !prdFilter.has(this.data.product[i])) continue;
        if (cntFilter && this.data.contract && !cntFilter.has(this.data.contract[i])) continue;

        const p = this.data.plan_amount ? (this.data.plan_amount[i] || 0) : 0;
        const f = this.data.fact_amount ? (this.data.fact_amount[i] || 0) : 0;
        const d = this.data.discount_amount ? (this.data.discount_amount[i] || 0) : 0;

        totalPlan += p;
        totalFact += f;
        totalDisc += d;
        if (this.data.outlet && f > 0) activeOutlets.add(this.data.outlet[i]);
        if (this.data.client && f > 0) activeClients.add(this.data.client[i]);
      }

      const execPct = totalPlan > 0 ? (totalFact / totalPlan) * 100 : null;
      const diffAbs = totalFact - totalPlan;
      return {
        totalPlan, totalFact, totalDisc, execPct, diffAbs,
        outletsCount: activeOutlets.size, clientsCount: activeClients.size,
      };
    },
    applyInstantKPIs(filters) {
      const res = this.compute(filters);
      if (!res) return;
      document.querySelectorAll('.kpi-card').forEach((card) => {
        const lbl = card.querySelector('.kpi-card-label')?.innerText?.toLowerCase() || '';
        const valEl = card.querySelector('.kpi-card-value');
        if (!valEl) return;
        if (lbl.includes('план') && !lbl.includes('выполнен') && !lbl.includes('отклонен')) {
          valEl.innerText = Math.round(res.totalPlan).toLocaleString('ru-RU') + '\u00A0₽';
          valEl.title = valEl.innerText;
        } else if (lbl.includes('факт')) {
          valEl.innerText = Math.round(res.totalFact).toLocaleString('ru-RU') + '\u00A0₽';
          valEl.title = valEl.innerText;
        } else if (lbl.includes('выполнение')) {
          valEl.innerText = res.execPct !== null ? res.execPct.toFixed(1) + '%' : 'н/д';
          valEl.title = valEl.innerText;
          const tag = card.querySelector('.kpi-status-tag');
          if (tag && res.execPct !== null) {
            tag.className = `kpi-status-tag ${res.execPct >= 100 ? 'status-green' : (res.execPct >= 90 ? 'status-amber' : 'status-red')}`;
            tag.innerHTML = `<span class="kpi-dot"></span>${res.execPct >= 100 ? 'Выполнен' : 'Отставание'}`;
          }
        } else if (lbl.includes('отклонение')) {
          const sign = res.diffAbs > 0 ? '+' : '';
          valEl.innerText = sign + Math.round(res.diffAbs).toLocaleString('ru-RU') + '\u00A0₽';
          valEl.title = valEl.innerText;
          const tag = card.querySelector('.kpi-status-tag');
          if (tag) {
            tag.className = `kpi-status-tag ${res.diffAbs >= 0 ? 'status-green' : 'status-red'}`;
          }
        } else if (lbl.includes('точки') || lbl.includes('активные точки')) {
          valEl.innerText = res.outletsCount.toLocaleString('ru-RU');
        } else if (lbl.includes('клиенты') || lbl.includes('активные клиенты')) {
          valEl.innerText = res.clientsCount.toLocaleString('ru-RU');
        }
      });
    },
  };

  // ================= Active Filters Chips UI =================
  function renderActiveFilterChips() {
    const bar = document.getElementById('active-filters-bar');
    const list = document.getElementById('active-filters-list');
    const btnReset = document.getElementById('btn-reset-active-filters');
    if (!bar || !list) return;

    list.innerHTML = '';
    const dimNames = {
      region: 'Регион',
      outlet: 'Точка',
      product: 'Продукт',
      contract: 'Договор',
    };

    let totalFiltersCount = 0;

    ['region', 'outlet', 'product', 'contract'].forEach((dim) => {
      const vals = activeFilters[dim] || [];
      vals.forEach((val) => {
        totalFiltersCount++;
        const chip = document.createElement('span');
        chip.className = 'active-filter-chip';
        chip.innerHTML = `
          <span class="chip-dim">${dimNames[dim] || dim}:</span>
          <span class="chip-val" title="${escapeHtml(val)}">${escapeHtml(val)}</span>
          <span class="chip-remove" title="Удалить фильтр">✕</span>
        `;
        chip.querySelector('.chip-remove').onclick = () => {
          filterSelections[dim].delete(val);
          filterSelectAllActive[dim] = false;
          activeFilters[dim] = Array.from(filterSelections[dim]);
          if (typeof ClientDataEngine !== 'undefined') {
            ClientDataEngine.applyInstantKPIs(activeFilters);
          }
          const msBox = document.getElementById('ms-' + dim);
          if (msBox) {
            const labelEl = msBox.querySelector('.ms-selected-text');
            if (labelEl) {
              const defaultTitles = { region: 'Все регионы', outlet: 'Все торговые точки', product: 'Все продукты', contract: 'Все договоры' };
              const sz = filterSelections[dim].size;
              labelEl.innerText = sz === 0 ? (defaultTitles[dim] || 'Все') : (sz === 1 ? filterSelections[dim].values().next().value : `${filterSelections[dim].values().next().value} (+${sz - 1})`);
            }
          }
          renderActiveFilterChips();
          debouncedUpdateControls({ filters: activeFilters }, 150);
        };
        list.appendChild(chip);
      });
    });

    if (totalFiltersCount > 0) {
      bar.style.display = 'flex';
      if (btnReset) {
        btnReset.onclick = resetAllFilters;
      }
    } else {
      bar.style.display = 'none';
    }
  }

  // ================= Searchable Multi-Select UI (Virtualized + 120ms Debounce) =================
  function renderFilters(options, selected, isFromControls = false) {
    setupMultiSelect('period', options.period || [], selected.period || [], 'Все периоды', isFromControls);
    setupMultiSelect('region', options.region || [], selected.region || [], 'Все регионы', isFromControls);
    setupMultiSelect('outlet', options.outlet || [], selected.outlet || [], 'Все торговые точки', isFromControls);
    setupMultiSelect('product', options.product || [], selected.product || [], 'Все продукты', isFromControls);
    setupMultiSelect('client', options.client || [], selected.client || [], 'Все клиенты', isFromControls);
    setupMultiSelect('contract', options.contract || [], selected.contract || [], 'Все договоры', isFromControls);

    const clientContainer = document.getElementById('filter-container-client');
    if (clientContainer) clientContainer.style.display = (options.client && options.client.length > 0) ? 'block' : 'none';
    const contractContainer = document.getElementById('filter-container-contract');
    if (contractContainer) contractContainer.style.display = (options.contract && options.contract.length > 0) ? 'block' : 'none';

    renderActiveFilterChips();
  }

  function setupMultiSelect(dim, allValues, selectedValues, defaultLabel, isFromControls = false) {
    const box = document.getElementById('ms-' + dim);
    if (!box) return;

    const isOpen = box.classList.contains('open');
    if (isOpen && isFromControls) {
      return; // Protect active user interaction: do not wipe DOM or reset selections
    }

    const labelEl = box.querySelector('.ms-selected-text');
    const itemsContainer = document.getElementById('ms-list-' + dim);
    const searchInput = box.querySelector('.ms-search-input');
    const btnSelectAll = box.querySelector('.ms-select-all');
    const btnClearAll = box.querySelector('.ms-clear-all');

    // Quick chips for period filter
    if (dim === 'period') {
      const chipsBar = box.querySelector('#ms-period-chips-bar');
      if (chipsBar) {
        chipsBar.querySelectorAll('.btn-period-chip').forEach((chip) => {
          chip.onclick = (e) => {
            e.stopPropagation();
            chipsBar.querySelectorAll('.btn-period-chip').forEach((c) => c.classList.remove('active'));
            chip.classList.add('active');
            const qk = chip.getAttribute('data-period-quick');
            if (qk === 'all') {
              filterSelections['period'].clear();
              filterSelectAllActive['period'] = false;
            } else if (qk === '2024' || qk === '2025' || qk === '2026') {
              filterSelections['period'] = new Set(allValues.filter((v) => String(v).startsWith(qk)));
            } else if (qk === 'Q1') {
              filterSelections['period'] = new Set(allValues.filter((v) => ['-01-', '-02-', '-03-'].some((m) => String(v).includes(m))));
            } else if (qk === 'Q2') {
              filterSelections['period'] = new Set(allValues.filter((v) => ['-04-', '-05-', '-06-'].some((m) => String(v).includes(m))));
            } else if (qk === 'Q3') {
              filterSelections['period'] = new Set(allValues.filter((v) => ['-07-', '-08-', '-09-'].some((m) => String(v).includes(m))));
            } else if (qk === 'Q4') {
              filterSelections['period'] = new Set(allValues.filter((v) => ['-10-', '-11-', '-12-'].some((m) => String(v).includes(m))));
            }
            updateLabel();
            activeFilters['period'] = Array.from(filterSelections['period']);
            ClientDataEngine.applyInstantKPIs(activeFilters);
            renderActiveFilterChips();
            debouncedUpdateControls({ filters: activeFilters }, 150);
          };
        });
      }
    }

    // Sync filterSelections with selectedValues from server
    if (selectedValues && selectedValues.length > 0) {
      filterSelections[dim] = new Set(selectedValues);
      filterSelectAllActive[dim] = (allValues.length > 0 && selectedValues.length >= allValues.length);
    } else {
      if (filterSelectAllActive[dim] && allValues.length > 0) {
        filterSelections[dim] = new Set(allValues);
      } else {
        filterSelections[dim] = new Set();
        filterSelectAllActive[dim] = false;
      }
    }

    function updateLabel() {
      const sz = filterSelections[dim].size;
      if (sz === 0 || (allValues.length > 0 && sz >= allValues.length)) {
        labelEl.innerText = defaultLabel;
        labelEl.title = defaultLabel;
      } else if (sz === 1) {
        const firstVal = filterSelections[dim].values().next().value;
        labelEl.innerText = firstVal;
        labelEl.title = firstVal;
      } else {
        const firstVal = filterSelections[dim].values().next().value;
        labelEl.innerText = `${firstVal} (+${sz - 1})`;
        labelEl.title = Array.from(filterSelections[dim]).join(', ');
      }
    }

    updateLabel();

    const currentSearch = (searchInput && document.activeElement === searchInput) ? searchInput.value.trim().toLowerCase() : '';
    let currentFiltered = allValues ? [...allValues] : [];
    if (currentSearch) {
      currentFiltered = currentFiltered.filter((v) => String(v).toLowerCase().includes(currentSearch));
    }

    const itemHeight = 28;
    const visibleCount = 14;

    function renderVirtualWindow() {
      if (!currentFiltered || currentFiltered.length === 0) {
        itemsContainer.innerHTML = '<div style="padding:10px 12px;font-size:12px;color:var(--text-muted);">Нет доступных значений</div>';
        return;
      }
      const totalHeight = currentFiltered.length * itemHeight;
      const scrollTop = itemsContainer.scrollTop || 0;
      const startIndex = Math.max(0, Math.floor(scrollTop / itemHeight) - 2);
      const endIndex = Math.min(currentFiltered.length, startIndex + visibleCount);
      const offsetY = startIndex * itemHeight;

      const visibleSlice = currentFiltered.slice(startIndex, endIndex);
      const rowsHtml = visibleSlice.map((val) => {
        const isChecked = filterSelections[dim].has(val);
        let displayVal = val;
        if (dim === 'period' && String(val).length >= 7) {
          try {
            const dt = new Date(val);
            if (!isNaN(dt.getTime())) {
              displayVal = dt.toLocaleDateString('ru-RU', { month: 'short', year: 'numeric' });
            }
          } catch (e) {}
        }
        return `
          <label class="ms-item" data-val="${escapeHtml(val)}">
            <input type="checkbox" class="ms-checkbox" value="${escapeHtml(val)}" ${isChecked ? 'checked' : ''} />
            <span title="${escapeHtml(val)}">${escapeHtml(displayVal)}</span>
          </label>
        `;
      }).join('');

      const prevScroll = itemsContainer.scrollTop || 0;
      itemsContainer.innerHTML = `
        <div class="ms-virtual-spacer" style="height:${totalHeight}px;">
          <div class="ms-virtual-rows" style="transform:translateY(${offsetY}px);">
            ${rowsHtml}
          </div>
        </div>
      `;
      itemsContainer.scrollTop = prevScroll;

      itemsContainer.querySelectorAll('.ms-checkbox').forEach((chk) => {
        chk.onchange = (e) => {
          e.stopPropagation();
          const val = chk.value;
          if (chk.checked) filterSelections[dim].add(val);
          else filterSelections[dim].delete(val);

          const isAll = (allValues.length > 0 && filterSelections[dim].size >= allValues.length);
          filterSelectAllActive[dim] = isAll;
          updateLabel();

          activeFilters[dim] = (isAll || filterSelections[dim].size === 0) ? [] : Array.from(filterSelections[dim]);
          ClientDataEngine.applyInstantKPIs(activeFilters);
          renderActiveFilterChips();
          debouncedUpdateControls({ filters: activeFilters }, 260);
        };
      });
    }

    itemsContainer.onscroll = () => {
      requestAnimationFrame(renderVirtualWindow);
    };

    renderVirtualWindow();

    // 4. Live Search with 120ms Debounce
    if (searchInput) {
      if (document.activeElement !== searchInput) {
        searchInput.value = '';
      }
      let debounceTimer = null;
      searchInput.oninput = () => {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(() => {
          const q = searchInput.value.trim().toLowerCase();
          currentFiltered = allValues.filter((v) => String(v).toLowerCase().includes(q));
          itemsContainer.scrollTop = 0;
          renderVirtualWindow();
        }, 120);
      };
    }

    // 5. Quick Actions
    if (btnSelectAll) {
      btnSelectAll.onclick = (e) => {
        e.stopPropagation();
        currentFiltered.forEach((v) => filterSelections[dim].add(v));
        const isAll = (allValues.length > 0 && filterSelections[dim].size >= allValues.length);
        filterSelectAllActive[dim] = isAll;
        updateLabel();

        // Update DOM checkboxes directly without wiping scroll
        itemsContainer.querySelectorAll('.ms-checkbox').forEach((c) => {
          c.checked = filterSelections[dim].has(c.value);
        });

        activeFilters[dim] = isAll ? [] : Array.from(filterSelections[dim]);
        ClientDataEngine.applyInstantKPIs(activeFilters);
        renderActiveFilterChips();
        debouncedUpdateControls({ filters: activeFilters }, 260);
      };
    }
    if (btnClearAll) {
      btnClearAll.onclick = (e) => {
        e.stopPropagation();
        currentFiltered.forEach((v) => filterSelections[dim].delete(v));
        filterSelectAllActive[dim] = false;
        updateLabel();

        // Update DOM checkboxes directly without wiping scroll
        itemsContainer.querySelectorAll('.ms-checkbox').forEach((c) => {
          c.checked = filterSelections[dim].has(c.value);
        });

        activeFilters[dim] = Array.from(filterSelections[dim]);
        ClientDataEngine.applyInstantKPIs(activeFilters);
        renderActiveFilterChips();
        debouncedUpdateControls({ filters: activeFilters }, 260);
      };
    }
  }

  function renderSwitchers(ctrl, sliceOptions = null) {
    if (sliceOptions && sliceOptions.length > 0 && sliceSwitchers) {
      const allowedKeys = new Set(sliceOptions.map((o) => o.key));
      sliceSwitchers.querySelectorAll('.pill').forEach((p) => {
        const k = p.getAttribute('data-slice');
        if (allowedKeys.has(k)) {
          p.style.display = 'inline-block';
          p.removeAttribute('disabled');
        } else {
          p.style.display = 'none';
        }
      });
    }
    if (ctrl.slice) {
      sliceSwitchers.querySelectorAll('.pill').forEach((p) => {
        p.classList.toggle('active', p.getAttribute('data-slice') === ctrl.slice);
      });
    }
    if (ctrl.granularity) {
      granularitySwitchers.querySelectorAll('.pill').forEach((p) => {
        p.classList.toggle('active', p.getAttribute('data-gran') === ctrl.granularity);
      });
    }
    if (metricSwitchers) {
      const activeM = ctrl.metric || 'default';
      metricSwitchers.querySelectorAll('.pill').forEach((p) => {
        p.classList.toggle('active', p.getAttribute('data-metric') === activeM);
      });
    }
    if (viewSwitchers) {
      const activeV = ctrl.view || 'abs';
      viewSwitchers.querySelectorAll('.pill').forEach((p) => {
        p.classList.toggle('active', p.getAttribute('data-view') === activeV);
      });
    }
  }

  // ================= 4 Plotly Charts Rendering =================
  function renderCharts(charts) {
    const activeSlots = new Set((charts || []).map((c) => c.slot));
    [1, 2, 3, 4].forEach((slot) => {
      const card = document.getElementById(`chart-slot-${slot}-card`);
      if (card) {
        card.style.display = activeSlots.has(slot) ? 'flex' : 'none';
      }
    });

    (charts || []).forEach((c) => {
      const slot = c.slot;
      const titleEl = document.getElementById(`chart-slot-${slot}-title`);
      const targetDiv = document.getElementById(`chart-slot-${slot}`);
      if (!targetDiv) return;

      if (titleEl) titleEl.innerText = c.title || `График ${slot}`;

      // Update Heatmap Toggle Button Icon for Slot 4
      if (slot === 4) {
        const btnHm = document.querySelector('[data-toggle-heatmap="4"]');
        if (btnHm) {
          if (c.type === 'heatmap') {
            btnHm.innerHTML = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>`;
            btnHm.title = 'Переключить на линейный график динамики';
          } else {
            btnHm.innerHTML = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/></svg>`;
            btnHm.title = 'Переключить на тепловую матрицу регионов';
          }
        }
      }

      const isHbar = c.type === 'hbar';
      const layout = {
        autosize: true,
        margin: {
          t: 24,
          r: 20,
          l: isHbar ? 140 : 54,
          b: (c.labels && c.labels.length > 8 && !isHbar) ? 58 : 36,
          pad: 4,
        },
        paper_bgcolor: 'transparent',
        plot_bgcolor: 'transparent',
        font: { family: 'Manrope, Inter, Segoe UI, sans-serif', size: 11, color: '#64748B' },
        colorway: ['#1D4ED8', '#E05A2B', '#64748B', '#0EA5E9', '#F59E0B', '#94A3B8'],
        hovermode: 'closest',
        barmode: 'group',
        bargap: 0.22,
        bargroupgap: 0.08,
        showlegend: Object.keys(c.series || {}).length > 1,
        legend: { orientation: 'h', y: -0.16, x: 0 },
        xaxis: {
          automargin: true,
          showgrid: false,
          rangeslider: { visible: false },
          tickangle: (c.labels && c.labels.length > 8 && !isHbar) ? -30 : 0,
          tickfont: { size: 10, color: '#64748B' },
        },
        yaxis: {
          automargin: true,
          gridcolor: '#F1F5F9',
          zerolinecolor: '#E2E8F0',
          tickfont: { size: 10, color: '#64748B' },
        },
      };

      let traces = [];

      // 1. Heatmap Mode (Slot 4)
      if (c.type === 'heatmap') {
        const hx = c.heatmap_x || c.labels || [];
        const hy = c.heatmap_y || [];
        const hz = c.heatmap_z || [];

        traces = [{
          x: hx,
          y: hy,
          z: hz,
          type: 'heatmap',
          colorscale: [
            [0.0, '#EF4444'],   // <80% red
            [0.85, '#F59E0B'],  // 85% amber
            [1.0, '#10B981'],   // 100% green
            [1.2, '#047857']    // >120% deep emerald
          ],
          hoverongaps: false,
          colorbar: {
            title: c.metric_label || '% вып.',
            titleside: 'top',
            thickness: 12,
            len: 0.85,
          },
        }];
        layout.xaxis.tickangle = 0;
        layout.showlegend = false;
      }
      // 2. Donut Mode (NEW-01: percent inside + bottom legend, no clipping)
      else if (c.type === 'donut') {
        const keys = Object.keys(c.series || {});
        const metricName = keys[0] || 'fact_amount';
        traces = [{
          labels: c.labels,
          values: c.series[metricName] || [],
          type: 'pie',
          hole: 0.55,
          textinfo: 'percent',
          textposition: 'inside',
          insidetextorientation: 'radial',
          hoverinfo: 'label+value+percent',
          outsidetextfont: { color: 'transparent' },
          insidetextfont: { color: '#FFFFFF', size: 11 },
          marker: {
            colors: ['#1D4ED8', '#E05A2B', '#64748B', '#0EA5E9', '#F59E0B', '#94A3B8'],
          },
        }];
        layout.uniformtext = { mode: 'hide', minsize: 9 };
        layout.showlegend = true;
        layout.legend = {
          orientation: 'h',
          yanchor: 'top',
          y: -0.15,
          xanchor: 'center',
          x: 0.5,
          font: { size: 10, color: '#64748B' },
        };
        layout.margin = { t: 15, r: 20, l: 20, b: 45, pad: 2 };
      }
      // 3. Horizontal Bar Mode (Slot 3: ТОП регионов / торговых точек, NEW-03)
      else if (c.type === 'hbar') {
        const keys = Object.keys(c.series || {});
        const metricName = keys[0] || 'fact_amount';
        const rawLabels = c.labels || [];
        const axisLabels = rawLabels.map((lbl) => {
          if (!lbl) return '';
          return lbl.length > 24 ? lbl.slice(0, 23) + '…' : lbl;
        });
        const isPctMetric = metricName.includes('pct') || (c.metrics_meta && c.metrics_meta[0] && c.metrics_meta[0].fmt === 'percent');
        const metricLabel = (c.metrics_meta && c.metrics_meta[0] ? c.metrics_meta[0].label : metricName);

        traces = [{
          x: c.series[metricName] || [],
          y: axisLabels,
          customdata: rawLabels,
          hovertemplate: isPctMetric
            ? `<b>%{customdata}</b><br>${metricLabel}: %{x:.1f}%<extra></extra>`
            : '<b>%{customdata}</b><br>Значение: %{x:,.0f} ₽<extra></extra>',
          type: 'bar',
          orientation: 'h',
          marker: {
            color: isPctMetric ? '#E05A2B' : '#1D4ED8',
            line: { width: 0 },
          },
        }];
        if (isPctMetric) {
          layout.xaxis.ticksuffix = '%';
        }
        layout.yaxis.autorange = 'reversed';
        layout.yaxis.automargin = true;
        layout.xaxis.automargin = true;
      }
      // 4. Line Chart Mode (NEW-02: Динамика выполнения плана)
      else if (c.type === 'line') {
        const keys = Object.keys(c.series || {});
        const isPctMetric = keys.some((k) => k.includes('pct')) || (c.metrics_meta && c.metrics_meta.some((m) => m.fmt === 'percent'));
        if (isPctMetric) {
          layout.yaxis.ticksuffix = '%';
        }
        keys.forEach((k, idx) => {
          const mLabel = (c.metrics_meta && c.metrics_meta[idx] ? c.metrics_meta[idx].label : k);
          traces.push({
            name: mLabel,
            x: c.labels,
            y: c.series[k],
            type: 'scatter',
            mode: 'lines+markers',
            line: { width: 3, color: idx === 0 ? '#1D4ED8' : '#E05A2B' },
            marker: { size: 6 },
            hovertemplate: `<b>%{x}</b><br>${mLabel}: %{y:.1f}${isPctMetric ? '%' : ''}<extra></extra>`,
          });
        });

        // Add 100% target threshold dotted line
        if (c.threshold) {
          layout.shapes = [{
            type: 'line',
            xref: 'paper',
            x0: 0,
            x1: 1,
            y0: c.threshold,
            y1: c.threshold,
            line: { color: '#EF4444', width: 2, dash: 'dot' },
          }];
        }
      }
      // 5. Grouped Bar / Standard Bar
      else {
        const keys = Object.keys(c.series || {});
        const palette = ['#1D4ED8', '#94A3B8', '#E05A2B', '#64748B'];
        keys.forEach((k, idx) => {
          traces.push({
            name: (c.metrics_meta && c.metrics_meta[idx] ? c.metrics_meta[idx].label : k),
            x: c.labels,
            y: c.series[k],
            type: 'bar',
            marker: { color: palette[idx % palette.length] },
          });
        });
      }

      Plotly.newPlot(targetDiv, traces, layout, {
        responsive: true,
        displayModeBar: false,
      }).then(() => {
        // Interactive Cross-Filtering: 1-click filter from chart elements
        targetDiv.on('plotly_click', (eventdata) => {
          if (!eventdata || !eventdata.points || eventdata.points.length === 0) return;
          const pt = eventdata.points[0];
          let clickedVal = null;
          if (c.type === 'donut' || c.type === 'pie') {
            clickedVal = pt.label;
          } else if (c.type === 'hbar') {
            clickedVal = pt.customdata || pt.y;
          } else if (c.type === 'heatmap') {
            clickedVal = pt.y;
          } else if (c.type === 'grouped_bar' || c.type === 'bar') {
            if (slot !== 1) {
              clickedVal = pt.x || pt.label;
            }
          }

          if (!clickedVal || clickedVal === 'Прочие' || clickedVal === 'Не определено') return;

          // Target dimension from current slice or chart dim
          const currentSlice = currentState?.controls?.slice || 'region';
          let targetDim = (slot === 2 || slot === 3) ? currentSlice : (c.dim && c.dim !== '$slice' ? c.dim : 'region');
          if (!['region', 'outlet', 'product', 'contract'].includes(targetDim)) {
            targetDim = 'region';
          }

          // Toggle behavior: if already filtered solely to this value, toggle off (clear)
          const setRef = filterSelections[targetDim] || new Set();
          if (setRef.size === 1 && setRef.has(clickedVal)) {
            filterSelections[targetDim].clear();
            filterSelectAllActive[targetDim] = false;
            activeFilters[targetDim] = [];
          } else {
            filterSelections[targetDim] = new Set([clickedVal]);
            filterSelectAllActive[targetDim] = false;
            activeFilters[targetDim] = [clickedVal];
          }

          if (typeof ClientDataEngine !== 'undefined') {
            ClientDataEngine.applyInstantKPIs(activeFilters);
          }
          renderActiveFilterChips();
          const msBox = document.getElementById('ms-' + targetDim);
          if (msBox) {
            const labelEl = msBox.querySelector('.ms-selected-text');
            if (labelEl) {
              const sz = filterSelections[targetDim].size;
              const defaultTitles = { region: 'Все регионы', outlet: 'Все торговые точки', product: 'Все продукты', contract: 'Все договоры' };
              labelEl.innerText = sz === 0 ? (defaultTitles[targetDim] || 'Все') : clickedVal;
            }
          }
          debouncedUpdateControls({ filters: activeFilters }, 100);
        });

        // Synchronized Zoom: Chart 1, Chart 4 axis + re-aggregating Chart 2 & 3
        if (slot === 1) {
          let syncing = false;
          let zoomDebounce = null;
          targetDiv.on('plotly_relayout', (eventdata) => {
            if (syncing) return;
            const target4 = document.getElementById('chart-slot-4');
            if (target4 && target4.data && (eventdata['xaxis.range[0]'] !== undefined || eventdata['xaxis.autorange'] !== undefined)) {
              syncing = true;
              const update = {};
              if (eventdata['xaxis.range[0]'] !== undefined) {
                update['xaxis.range[0]'] = eventdata['xaxis.range[0]'];
                update['xaxis.range[1]'] = eventdata['xaxis.range[1]'];
              }
              if (eventdata['xaxis.autorange'] !== undefined) {
                update['xaxis.autorange'] = eventdata['xaxis.autorange'];
              }
              Plotly.relayout(target4, update).finally(() => { syncing = false; });
            }

            // Synchronize Charts 2 & 3: re-aggregate structure & top ranking over zoomed slice
            if (eventdata['xaxis.range[0]'] !== undefined && eventdata['xaxis.range[1]'] !== undefined) {
              clearTimeout(zoomDebounce);
              zoomDebounce = setTimeout(() => {
                const r0 = String(eventdata['xaxis.range[0]']).substring(0, 10);
                const r1 = String(eventdata['xaxis.range[1]']).substring(0, 10);
                updateControls({ zoom_range: [r0, r1] });
              }, 250);
            } else if (eventdata['xaxis.autorange'] !== undefined) {
              clearTimeout(zoomDebounce);
              zoomDebounce = setTimeout(() => {
                updateControls({ zoom_range: null });
              }, 150);
            }
          });
        }
      });
    });
  }

  // ================= Table State, Sorting & Pagination (BUG-12, BUG-13, BUG-14, NEW-07) =================
  let currentTableData = null;
  let tableCurrentPage = 1;
  let tablePageSize = 25;
  let tableSortColumn = null;
  let tableSortDir = 'asc';
  let tableSearchQuery = '';

  function formatTableCell(val, col) {
    if (val === null || val === undefined || val === '') return '—';
    const isNum = typeof val === 'number';
    if (!isNum) return String(val);

    const name = String(col.name || '').toLowerCase();
    const isPercent = col.fmt === 'percent' || name.includes('pct') || name.includes('exec') || name.includes('share') || name.includes('доля');
    const isMoney = col.fmt === 'money' || col.unit === 'rub' || name.includes('amount') || name.includes('fact') || name.includes('plan') || name.includes('diff') || name.includes('disc');
    const isInt = col.fmt === 'int' || col.unit === 'pcs' || col.unit === 'cnt' || name.includes('cnt') || name.includes('count') || Number.isInteger(val);

    if (isPercent) {
      return Number(val).toLocaleString('ru-RU', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + '%';
    }
    if (isMoney) {
      return Math.round(Number(val)).toLocaleString('ru-RU') + '\u00A0₽';
    }
    if (isInt && Math.abs(val) >= 1) {
      return Math.round(Number(val)).toLocaleString('ru-RU');
    }
    return Number(val).toLocaleString('ru-RU', { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  }

  function renderTable(table) {
    currentTableData = table;
    const thead = document.getElementById('data-table-head');
    const tbody = document.getElementById('data-table-body');
    const infoText = document.getElementById('table-info-text');
    const pagBar = document.getElementById('table-pagination-bar');
    const pagInfo = document.getElementById('table-pagination-info');
    const btnPrev = document.getElementById('btn-table-prev');
    const btnNext = document.getElementById('btn-table-next');
    const pageIndicator = document.getElementById('table-page-indicator');
    const btnLoadMore = document.getElementById('btn-table-load-more');

    if (!table || !table.rows || table.rows.length === 0) {
      thead.innerHTML = '';
      tbody.innerHTML = '<tr><td style="padding:20px;text-align:center;color:var(--text-muted)">Таблица пуста</td></tr>';
      tableRowsBadge.innerText = '0';
      if (pagBar) pagBar.style.display = 'none';
      return;
    }

    if (pagBar) pagBar.style.display = 'flex';
    const totalRowsCount = table.total_rows || table.rows.length;
    tableRowsBadge.innerText = totalRowsCount.toLocaleString('ru-RU');

    // Filter rows by quick search (NEW-07)
    let processedRows = [...table.rows];
    if (tableSearchQuery) {
      const q = tableSearchQuery.toLowerCase();
      processedRows = processedRows.filter((r) => {
        return Object.values(r).some((v) => v !== null && v !== undefined && String(v).toLowerCase().includes(q));
      });
    }

    // Sorting logic (BUG-13)
    if (tableSortColumn) {
      processedRows.sort((a, b) => {
        let va = a[tableSortColumn];
        let vb = b[tableSortColumn];
        if (va === null || va === undefined) return 1;
        if (vb === null || vb === undefined) return -1;
        if (typeof va === 'number' && typeof vb === 'number') {
          return tableSortDir === 'asc' ? va - vb : vb - va;
        }
        return tableSortDir === 'asc'
          ? String(va).localeCompare(String(vb), 'ru')
          : String(vb).localeCompare(String(va), 'ru');
      });
    }

    const totalPages = Math.max(1, Math.ceil(processedRows.length / tablePageSize));
    if (tableCurrentPage > totalPages) tableCurrentPage = totalPages;
    if (tableCurrentPage < 1) tableCurrentPage = 1;

    const startIdx = (tableCurrentPage - 1) * tablePageSize;
    const endIdx = Math.min(processedRows.length, startIdx + tablePageSize);
    const visibleSlice = processedRows.slice(startIdx, endIdx);

    if (tableSearchQuery) {
      infoText.innerText = `Найдено: ${processedRows.length} из ${table.rows.length} строк по запросу «${tableSearchQuery}»`;
    } else {
      infoText.innerText = `Плоская витрина: ${totalRowsCount.toLocaleString('ru-RU')} строк всего (загружено ${table.rows.length})`;
    }
    if (pagInfo) {
      pagInfo.innerText = processedRows.length === 0
        ? 'Строк не найдено'
        : `Показано ${startIdx + 1}–${endIdx} из ${processedRows.length} строк`;
    }
    if (pageIndicator) {
      pageIndicator.innerText = `Стр. ${tableCurrentPage} из ${totalPages}`;
    }
    if (btnPrev) btnPrev.disabled = tableCurrentPage <= 1;
    if (btnNext) btnNext.disabled = tableCurrentPage >= totalPages;

    // Headers with calc badge, sorting arrow and alignment
    thead.innerHTML = `<tr>${table.columns.map((c) => {
      const isNum = c.role === 'measure' || c.role === 'calc' || c.fmt === 'money' || c.fmt === 'percent' || c.fmt === 'int';
      const isCalc = c.role === 'calc';
      const isSorted = tableSortColumn === c.name;
      const arrow = isSorted ? (tableSortDir === 'asc' ? '<span class="sort-arrow">▲</span>' : '<span class="sort-arrow">▼</span>') : '';
      const cls = `${isNum ? 'num-head' : ''} ${isCalc ? 'calc-col-head' : ''}`.trim();
      const calcBadge = isCalc ? ' <span style="font-size:9.5px;padding:1px 5px;background:#10B981;color:#fff;border-radius:4px;vertical-align:middle;font-weight:700;">calc</span>' : '';
      return `<th class="${cls}" data-col="${escapeHtml(c.name)}" title="Нажмите для сортировки">${escapeHtml(c.label || c.name)}${calcBadge}${arrow}</th>`;
    }).join('')}</tr>`;

    // Bind sorting header clicks
    thead.querySelectorAll('th').forEach((th) => {
      th.onclick = () => {
        const col = th.getAttribute('data-col');
        if (tableSortColumn === col) {
          tableSortDir = tableSortDir === 'asc' ? 'desc' : 'asc';
        } else {
          tableSortColumn = col;
          tableSortDir = 'desc';
        }
        renderTable(currentTableData);
      };
    });

    // Rows with consistent Intl formatting (BUG-14)
    tbody.innerHTML = visibleSlice
      .map((row) => {
        return `<tr>${table.columns
          .map((c) => {
            const val = row[c.name];
            const isNum = typeof val === 'number';
            const isCalc = c.role === 'calc';
            const formatted = formatTableCell(val, c);
            const cls = `${isNum ? 'num-cell' : ''} ${isCalc ? 'calc-col-cell' : ''}`.trim();
            return `<td class="${cls}">${escapeHtml(String(formatted))}</td>`;
          })
          .join('')}</tr>`;
      })
      .join('');

    // Pagination button event handlers (BUG-12)
    if (btnPrev) {
      btnPrev.onclick = () => {
        if (tableCurrentPage > 1) {
          tableCurrentPage--;
          renderTable(currentTableData);
        }
      };
    }
    if (btnNext) {
      btnNext.onclick = () => {
        if (tableCurrentPage < totalPages) {
          tableCurrentPage++;
          renderTable(currentTableData);
        }
      };
    }
    if (btnLoadMore) {
      btnLoadMore.onclick = () => {
        tablePageSize = tablePageSize === 25 ? 50 : (tablePageSize === 50 ? 100 : 25);
        btnLoadMore.innerText = tablePageSize === 100 ? 'По 25 строк' : `По ${tablePageSize === 25 ? 50 : 100} строк`;
        renderTable(currentTableData);
      };
    }
  }

  // ================= Demo Prompts Chips =================
  async function loadDemoPrompts() {
    try {
      const cats = await fetchApi('/api/demo/prompts');
      demoChipsContainer.innerHTML = '';
      cats.forEach((cat) => {
        cat.items.forEach((item) => {
          const chip = document.createElement('button');
          chip.className = 'chip';
          chip.innerText = item.title;
          chip.title = item.text;
          chip.onclick = () => {
            sendMessage(item.text);
          };
          demoChipsContainer.appendChild(chip);
        });
      });
    } catch (e) {
      console.log('Could not load demo prompts', e);
    }
  }

  // ================= Saved Dashboards Modal =================
  let cachedDashboards = [];
  let dashboardsSortMode = 'date';
  let dashboardsFilterQuery = '';

  async function openDashboardsModal() {
    modalDashboards.classList.add('show');
    dashboardsList.innerHTML = '<div style="padding:16px;text-align:center">Загрузка каталога...</div>';
    try {
      const items = await fetchApi('/api/dashboards');
      cachedDashboards = items || [];
      renderDashboardsFiltered();
    } catch (e) {
      dashboardsList.innerHTML = `<div style="color:var(--danger)">Не удалось загрузить список: ${e.message}</div>`;
    }
  }

  function renderDashboardsFiltered() {
    let items = [...cachedDashboards];
    if (dashboardsFilterQuery) {
      const q = dashboardsFilterQuery.toLowerCase();
      items = items.filter((item) => {
        const titleMatch = String(item.title || '').toLowerCase().includes(q);
        const queryMatch = String(item.query || '').toLowerCase().includes(q);
        return titleMatch || queryMatch;
      });
    }

    if (dashboardsSortMode === 'name') {
      items.sort((a, b) => String(a.title || '').localeCompare(String(b.title || ''), 'ru'));
    } else {
      items.sort((a, b) => new Date(b.updated_at || 0) - new Date(a.updated_at || 0));
    }

    renderDashboardsList(items);
  }

  function renderDashboardsList(items) {
    if (!items || items.length === 0) {
      dashboardsList.innerHTML = `<div style="padding:24px;text-align:center;color:var(--text-muted)">${dashboardsFilterQuery ? `По запросу «${escapeHtml(dashboardsFilterQuery)}» ничего не найдено` : 'Нет сохранённых дашбордов'}</div>`;
      return;
    }

    dashboardsList.innerHTML = items
      .map((item) => `
        <div class="dashboard-card-item">
          <div>
            <div class="dash-item-title">${escapeHtml(item.title)}</div>
            <div class="dash-item-meta">${escapeHtml(item.query)} • v${item.version} • ${new Date(item.updated_at).toLocaleDateString('ru-RU')}</div>
          </div>
          <div class="dash-item-actions">
            <button class="btn btn-sm btn-primary" onclick="window.openDashboardById('${item.id}')">Открыть</button>
            <button class="btn btn-sm btn-secondary" onclick="window.copyDashboardById('${item.id}')">Копия</button>
            <button class="btn btn-sm btn-outline" style="color:var(--danger)" onclick="window.deleteDashboardById('${item.id}')">Удалить</button>
          </div>
        </div>
      `)
      .join('');
  }

  window.openDashboardById = async function (did) {
    try {
      modalDashboards.classList.remove('show');
      const res = await fetchApi(`/api/dashboards/${did}/open?sid=${sessionId}`, { method: 'POST' });
      if (res.state) renderState(res.state);
      showToast('Дашборд успешно открыт', 'info');
    } catch (e) {
      showToast('Ошибка при открытии дашборда', 'error');
    }
  };

  window.copyDashboardById = async function (did) {
    try {
      await fetchApi(`/api/dashboards/${did}/copy`, { method: 'POST' });
      await openDashboardsModal();
      await refreshDashboardsCount();
      showToast('Копия дашборда создана', 'success');
    } catch (e) {
      showToast('Ошибка при копировании дашборда', 'error');
    }
  };

  window.deleteDashboardById = async function (did) {
    if (confirm('Вы уверены, что хотите удалить этот дашборд?')) {
      try {
        await fetchApi(`/api/dashboards/${did}`, { method: 'DELETE' });
        await openDashboardsModal();
        await refreshDashboardsCount();
        showToast('Дашборд удалён', 'info');
      } catch (e) {
        showToast('Ошибка при удалении дашборда', 'error');
      }
    }
  };

  async function refreshDashboardsCount() {
    try {
      const list = await fetchApi('/api/dashboards');
      dashboardsCount.innerText = list.length;
    } catch (e) {}
  }

  // ================= Security Audit Modal =================
  async function openAuditModal() {
    modalAudit.classList.add('show');
    auditTbody.innerHTML = '<tr><td colspan="5" style="text-align:center;padding:16px;">Загрузка журнала ИБ...</td></tr>';
    try {
      const records = await fetchApi('/api/meta/audit');
      if (!records || records.length === 0) {
        auditTbody.innerHTML = `
          <tr>
            <td colspan="5">
              <div class="audit-empty-state">
                <div class="audit-shield"><svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="#1D4ED8" stroke-width="1.8"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg></div>
                <h4>Активных инцидентов не зафиксировано</h4>
                <p>
                  Все выполненные операции соответствуют эшелонированной политике безопасности <strong>Zero Data Leakage</strong>.
                  Система непрерывно фильтрует SQL-запросы на этапе синтаксического дерева и изолирует ядро вычислений.
                </p>
                <div class="audit-rules-list">
                  <span>AST-валидация sqlglot</span>
                  <span>Запрет DDL (DROP, CREATE, ALTER)</span>
                  <span>Запрет DML (UPDATE, DELETE, INSERT)</span>
                  <span>DuckDB Read-Only режим</span>
                  <span>Песочница Polars DAG</span>
                  <span>Таймаут выполнения 3.0с</span>
                </div>
              </div>
            </td>
          </tr>
        `;
        return;
      }
      auditTbody.innerHTML = records
        .map((r) => `
          <tr style="background:#FFF8F8;">
            <td style="white-space:nowrap;font-size:12px;">${r.ts ? r.ts.replace('T', ' ').substring(0, 19) : ''}</td>
            <td><span style="display:inline-block;padding:2px 8px;border-radius:9999px;font-size:11px;font-weight:700;background:#FEE2E2;color:#991B1B;">ЗАБЛОКИРОВАНО</span></td>
            <td style="font-size:12px;"><strong>Уровень ${r.level !== undefined ? r.level : 1}</strong></td>
            <td><code style="background:#F1F5F9;padding:2px 6px;border-radius:4px;color:#0F172A;font-size:11px;">${escapeHtml(r.rule || r.code || '')}</code></td>
            <td style="color:#B91C1C;font-family:monospace;font-size:12px;">${escapeHtml(r.input || r.message || '')}</td>
          </tr>
        `)
        .join('');
    } catch (e) {
      auditTbody.innerHTML = `<tr><td colspan="5" style="color:var(--danger)">Ошибка: ${e.message}</td></tr>`;
    }
  }

  // Utilities
  function escapeHtml(str) {
    if (!str) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  // Run on page load
  document.addEventListener('DOMContentLoaded', init);
})();
