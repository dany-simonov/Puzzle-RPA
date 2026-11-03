/**
 * Puzzle RPA BI — Interactive Client Application
 * Zero Data Leakage Architecture (Client-Side Rendering & Filtering)
 */

(function () {
  'use strict';

  // 1. Session Initialization
  let sessionId = sessionStorage.getItem('puzzle_bi_sid');
  if (!sessionId) {
    sessionId = 's_' + Math.random().toString(36).substring(2, 10);
    sessionStorage.setItem('puzzle_bi_sid', sessionId);
  }

  let currentState = null;
  let isSending = false;
  let activeFilters = { region: [], outlet: [], product: [] };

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

  // Modals & Export
  const btnOpenTech = document.getElementById('btn-open-tech');
  const modalTech = document.getElementById('modal-tech');
  const btnCloseTech = document.getElementById('btn-close-tech');

  const btnOpenDashboards = document.getElementById('btn-open-dashboards');
  const modalDashboards = document.getElementById('modal-dashboards');
  const btnCloseDashboards = document.getElementById('btn-close-dashboards');
  const dashboardsList = document.getElementById('dashboards-list');
  const dashboardsSearch = document.getElementById('dashboards-search');
  const dashboardsCount = document.getElementById('dashboards-count');

  const btnOpenAudit = document.getElementById('btn-open-audit');
  const modalAudit = document.getElementById('modal-audit');
  const btnCloseAudit = document.getElementById('btn-close-audit');
  const auditTbody = document.getElementById('audit-tbody');

  const btnExportMenu = document.getElementById('btn-export-menu');
  const exportDropdown = document.getElementById('export-dropdown');
  const tableRowsBadge = document.getElementById('table-rows-badge');

  // ================= Init =================
  async function init() {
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

    // Undo / Redo
    btnUndo.addEventListener('click', async () => {
      await fetchApi(`/api/session/${sessionId}/undo`, { method: 'POST' });
      await fetchSessionState();
    });

    btnRedo.addEventListener('click', async () => {
      await fetchApi(`/api/session/${sessionId}/redo`, { method: 'POST' });
      await fetchSessionState();
    });

    btnNewChat.addEventListener('click', () => {
      sessionStorage.removeItem('puzzle_bi_sid');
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

    // Modals
    btnOpenDashboards.addEventListener('click', openDashboardsModal);
    btnCloseDashboards.addEventListener('click', () => modalDashboards.classList.remove('show'));

    btnOpenAudit.addEventListener('click', openAuditModal);
    btnCloseAudit.addEventListener('click', () => modalAudit.classList.remove('show'));

    if (btnOpenTech && modalTech) {
      btnOpenTech.addEventListener('click', () => modalTech.classList.add('show'));
      btnCloseTech.addEventListener('click', () => modalTech.classList.remove('show'));
    }

    // Close modals when clicking backdrop
    [modalDashboards, modalAudit, modalTech].forEach((m) => {
      if (m) {
        m.addEventListener('click', (e) => {
          if (e.target === m) m.classList.remove('show');
        });
      }
    });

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

    // Clear all filters
    btnClearFilters.addEventListener('click', async () => {
      activeFilters = { region: [], outlet: [], product: [] };
      if (typeof ClientDataEngine !== 'undefined') {
        ClientDataEngine.applyInstantKPIs(activeFilters);
      }
      await updateControls({ clear_filters: ['*'] });
    });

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

    // Chart Tools: Expand / Collapse and Remove
    document.querySelectorAll('[data-expand]').forEach((btn) => {
      btn.onclick = () => {
        const slot = btn.getAttribute('data-expand');
        const card = document.getElementById(`chart-slot-${slot}-card`);
        if (card) {
          const isFull = card.classList.toggle('full-width');
          btn.innerText = isFull ? '⤡' : '⤢';
          btn.title = isFull ? 'Свернуть' : 'Развернуть на всю ширину';
          if (isFull) {
            card.dataset.prevWidth = card.style.width;
            card.style.width = '100%';
          } else {
            card.style.width = card.dataset.prevWidth || '';
          }
          const targetDiv = document.getElementById(`chart-slot-${slot}`);
          if (targetDiv && window.Plotly && targetDiv.data) {
            setTimeout(() => Plotly.Plots.resize(targetDiv), 80);
          }
        }
      };
    });

    document.querySelectorAll('[data-remove]').forEach((btn) => {
      btn.onclick = () => {
        const slot = btn.getAttribute('data-remove');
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
    btnSend.disabled = true;

    // Append User Bubble
    appendUserMessage(text);

    // Append Bot Thinking Placeholder
    const thinkingId = 'thinking_' + Date.now();
    appendBotMessage('<span class="thinking-spinner">⏳ Анализирую запрос...</span>', thinkingId);

    try {
      const data = await fetchApi('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId, message: text }),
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
        thinkingEl.innerHTML = `<span style="color:var(--danger)">⚠️ Ошибка: ${err.message}</span>`;
      }
    } finally {
      isSending = false;
      btnSend.disabled = false;
      chatInput.focus();
    }
  }

  async function updateControls(delta) {
    try {
      const res = await fetchApi(`/api/session/${sessionId}/controls`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(delta),
      });
      if (res.state) {
        renderState(res.state);
      }
    } catch (e) {
      console.error('Failed to update controls', e);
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
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2a2 2 0 0 1 2 2v2a2 2 0 0 1-2 2 2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z"/><rect x="4" y="8" width="16" height="12" rx="4"/><circle cx="9" cy="14" r="1.5"/><circle cx="15" cy="14" r="1.5"/></svg>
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
              🛡️ <strong>Безопасность (Уровень ${ev.level}):</strong> ${escapeHtml(ev.message)}
              <div style="font-size:10px; margin-top:4px; opacity:0.8;">Правило: ${escapeHtml(ev.rule || ev.code)}</div>
            </div>
          `;
        } else if (ev.type === 'saved') {
          html += `<div class="msg-hint">💾 Дашборд успешно сохранён как <strong>«${escapeHtml(ev.meta.title)}»</strong> (v${ev.meta.version}).</div>`;
        } else if (ev.type === 'calc') {
          html += `<div class="msg-hint">⚡ Добавлена расчётная колонка <strong>«${escapeHtml(ev.label)}»</strong>.</div>`;
        }
      });
    }

    appendBotMessage(html);

    // Bind clarify button clicks
    chatMessages.querySelectorAll('.clarify-btn').forEach((btn) => {
      btn.onclick = () => {
        const q = btn.getAttribute('data-query');
        sendMessage(q);
      };
    });
  }

  function scrollChatBottom() {
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  // ================= State & Visual Rendering =================
  function renderState(state) {
    currentState = state;
    if (typeof ClientDataEngine !== 'undefined') {
      ClientDataEngine.init(state);
    }

    // Update Undo / Redo buttons
    btnUndo.disabled = !state.history || state.history.length <= 1;
    btnRedo.disabled = false;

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

    // Sync activeFilters from server controls
    const ctrlFilters = (state.controls && state.controls.filters) || {};
    activeFilters = {
      region: ctrlFilters.region ? [...ctrlFilters.region] : [],
      outlet: ctrlFilters.outlet ? [...ctrlFilters.outlet] : [],
      product: ctrlFilters.product ? [...ctrlFilters.product] : [],
    };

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
    renderFilters(state.filter_options || {}, activeFilters);
    renderSwitchers(state.controls || {});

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
          statusHtml = `<span class="kpi-status-tag ${cls}">${val >= 100 ? '● Выполнен' : '● Отставание'}</span>`;
        } else if (k.type === 'dynamics') {
          const val = Number(k.value);
          const cls = val >= 0 ? 'status-green' : 'status-red';
          const arrow = val >= 0 ? '▲ +' : '▼ ';
          statusHtml = `<span class="kpi-status-tag ${cls}">${arrow}${Math.abs(val).toFixed(1)}%</span>`;
        }
      }

      card.innerHTML = `
        <div class="kpi-card-label">${escapeHtml(k.label)}</div>
        <div class="kpi-card-value">${escapeHtml(k.text || 'н/д')}</div>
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

      for (let i = 0; i < n; i++) {
        if (regFilter && !regFilter.has(this.data.region[i])) continue;
        if (outFilter && !outFilter.has(this.data.outlet[i])) continue;
        if (prdFilter && !prdFilter.has(this.data.product[i])) continue;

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
          valEl.innerText = Math.round(res.totalPlan).toLocaleString('ru-RU') + ' ₽';
        } else if (lbl.includes('факт')) {
          valEl.innerText = Math.round(res.totalFact).toLocaleString('ru-RU') + ' ₽';
        } else if (lbl.includes('выполнение')) {
          valEl.innerText = res.execPct !== null ? res.execPct.toFixed(1) + '%' : 'н/д';
          const tag = card.querySelector('.kpi-status-tag');
          if (tag && res.execPct !== null) {
            tag.className = `kpi-status-tag ${res.execPct >= 100 ? 'status-green' : (res.execPct >= 90 ? 'status-amber' : 'status-red')}`;
            tag.innerText = res.execPct >= 100 ? '● Выполнен' : '● Отставание';
          }
        } else if (lbl.includes('отклонение')) {
          const sign = res.diffAbs > 0 ? '+' : '';
          valEl.innerText = sign + Math.round(res.diffAbs).toLocaleString('ru-RU') + ' ₽';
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

  // ================= Searchable Multi-Select UI (Virtualized + 120ms Debounce) =================
  function renderFilters(options, selected) {
    setupMultiSelect('region', options.region || [], selected.region || [], 'Все регионы');
    setupMultiSelect('outlet', options.outlet || [], selected.outlet || [], 'Все торговые точки');
    setupMultiSelect('product', options.product || [], selected.product || [], 'Все продукты');
  }

  function setupMultiSelect(dim, allValues, selectedValues, defaultLabel) {
    const box = document.getElementById('ms-' + dim);
    if (!box) return;

    const labelEl = box.querySelector('.ms-selected-text');
    const itemsContainer = document.getElementById('ms-list-' + dim);
    const searchInput = box.querySelector('.ms-search-input');
    const btnSelectAll = box.querySelector('.ms-select-all');
    const btnClearAll = box.querySelector('.ms-clear-all');

    // 1. Update Trigger Button Label
    if (!selectedValues || selectedValues.length === 0) {
      labelEl.innerText = defaultLabel;
      labelEl.title = defaultLabel;
    } else if (selectedValues.length === 1) {
      labelEl.innerText = selectedValues[0];
      labelEl.title = selectedValues[0];
    } else {
      labelEl.innerText = `${selectedValues[0]} (+${selectedValues.length - 1})`;
      labelEl.title = selectedValues.join(', ');
    }

    const selSet = new Set(selectedValues);
    let currentFiltered = allValues ? [...allValues] : [];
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
        const isChecked = selSet.has(val);
        return `
          <label class="ms-item" data-val="${escapeHtml(val)}">
            <input type="checkbox" class="ms-checkbox" value="${escapeHtml(val)}" ${isChecked ? 'checked' : ''} />
            <span title="${escapeHtml(val)}">${escapeHtml(val)}</span>
          </label>
        `;
      }).join('');

      itemsContainer.innerHTML = `
        <div class="ms-virtual-spacer" style="height:${totalHeight}px;">
          <div class="ms-virtual-rows" style="transform:translateY(${offsetY}px);">
            ${rowsHtml}
          </div>
        </div>
      `;

      itemsContainer.querySelectorAll('.ms-checkbox').forEach((chk) => {
        chk.onchange = (e) => {
          e.stopPropagation();
          const val = chk.value;
          if (chk.checked) selSet.add(val);
          else selSet.delete(val);
          activeFilters[dim] = Array.from(selSet);
          // Instant 0ms KPI update on client
          ClientDataEngine.applyInstantKPIs(activeFilters);
          updateControls({ filters: activeFilters });
        };
      });
    }

    itemsContainer.onscroll = () => {
      requestAnimationFrame(renderVirtualWindow);
    };

    renderVirtualWindow();

    // 4. Live Search with 120ms Debounce
    if (searchInput) {
      searchInput.value = '';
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
        currentFiltered.forEach((v) => selSet.add(v));
        activeFilters[dim] = Array.from(selSet);
        ClientDataEngine.applyInstantKPIs(activeFilters);
        updateControls({ filters: activeFilters });
      };
    }
    if (btnClearAll) {
      btnClearAll.onclick = (e) => {
        e.stopPropagation();
        currentFiltered.forEach((v) => selSet.delete(v));
        activeFilters[dim] = Array.from(selSet);
        ClientDataEngine.applyInstantKPIs(activeFilters);
        updateControls({ filters: activeFilters });
      };
    }
  }

  function renderSwitchers(ctrl) {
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
            btnHm.innerText = '📈';
            btnHm.title = 'Переключить на линейный график динамики';
          } else {
            btnHm.innerText = '▦';
            btnHm.title = 'Переключить на тепловую матрицу регионов';
          }
        }
      }

      const layout = {
        margin: { t: 25, r: 25, l: 65, b: 50 },
        paper_bgcolor: 'transparent',
        plot_bgcolor: 'transparent',
        font: { family: 'Inter, Segoe UI, sans-serif', size: 11, color: '#64748B' },
        hovermode: 'closest',
        barmode: 'group',
        bargap: 0.24,
        bargroupgap: 0.08,
        showlegend: Object.keys(c.series || {}).length > 1,
        legend: { orientation: 'h', y: -0.18, x: 0 },
        xaxis: {
          showgrid: false,
          tickangle: (c.labels && c.labels.length > 8) ? -30 : 0,
        },
        yaxis: {
          gridcolor: '#F1F5F9',
          zerolinecolor: '#E2E8F0',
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
      // 2. Donut Mode
      else if (c.type === 'donut') {
        const keys = Object.keys(c.series || {});
        const metricName = keys[0] || 'fact_amount';
        traces = [{
          labels: c.labels,
          values: c.series[metricName] || [],
          type: 'pie',
          hole: 0.55,
          textinfo: 'label+percent',
          hoverinfo: 'label+value+percent',
          marker: {
            colors: ['#2563EB', '#38BDF8', '#10B981', '#F59E0B', '#6366F1', '#EC4899', '#CBD5E1'],
          },
        }];
        layout.showlegend = false;
      }
      // 3. Horizontal Bar Mode
      else if (c.type === 'hbar') {
        const keys = Object.keys(c.series || {});
        const metricName = keys[0] || 'fact_amount';
        traces = [{
          x: c.series[metricName] || [],
          y: c.labels,
          type: 'bar',
          orientation: 'h',
          marker: {
            color: '#2563EB',
            line: { width: 0 },
          },
        }];
        layout.yaxis.autorange = 'reversed';
      }
      // 4. Line Chart Mode
      else if (c.type === 'line') {
        const keys = Object.keys(c.series || {});
        keys.forEach((k, idx) => {
          traces.push({
            name: (c.metrics_meta && c.metrics_meta[idx] ? c.metrics_meta[idx].label : k),
            x: c.labels,
            y: c.series[k],
            type: 'scatter',
            mode: 'lines+markers',
            line: { width: 3, color: idx === 0 ? '#2563EB' : '#10B981' },
            marker: { size: 6 },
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
        const palette = ['#2563EB', '#93C5FD', '#10B981'];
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

  // ================= Table Preview Rendering =================
  function renderTable(table) {
    const thead = document.getElementById('data-table-head');
    const tbody = document.getElementById('data-table-body');
    const infoText = document.getElementById('table-info-text');

    if (!table || !table.rows || table.rows.length === 0) {
      thead.innerHTML = '';
      tbody.innerHTML = '<tr><td style="padding:20px;text-align:center;color:var(--text-muted)">Таблица пуста</td></tr>';
      tableRowsBadge.innerText = '0';
      return;
    }

    tableRowsBadge.innerText = table.total_rows.toLocaleString('ru-RU');
    infoText.innerText = `Показано ${table.rows.length} из ${table.total_rows.toLocaleString('ru-RU')} строк плоской витрины`;

    // Headers
    thead.innerHTML = `<tr>${table.columns.map((c) => `<th>${escapeHtml(c.label || c.name)}</th>`).join('')}</tr>`;

    // Rows
    tbody.innerHTML = table.rows
      .map((row) => {
        return `<tr>${table.columns
          .map((c) => {
            const val = row[c.name];
            let formatted = val;
            if (val === null || val === undefined) formatted = '—';
            else if (typeof val === 'number') {
              formatted = val.toLocaleString('ru-RU', { maximumFractionDigits: 2 });
            }
            return `<td>${escapeHtml(String(formatted))}</td>`;
          })
          .join('')}</tr>`;
      })
      .join('');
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
  async function openDashboardsModal() {
    modalDashboards.classList.add('show');
    dashboardsList.innerHTML = '<div style="padding:16px;text-align:center">Загрузка каталога...</div>';
    try {
      const items = await fetchApi('/api/dashboards');
      renderDashboardsList(items);
    } catch (e) {
      dashboardsList.innerHTML = `<div style="color:var(--danger)">Не удалось загрузить список: ${e.message}</div>`;
    }
  }

  function renderDashboardsList(items) {
    if (!items || items.length === 0) {
      dashboardsList.innerHTML = '<div style="padding:24px;text-align:center;color:var(--text-muted)">Нет сохранённых дашбордов</div>';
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
    modalDashboards.classList.remove('show');
    const res = await fetchApi(`/api/dashboards/${did}/open?sid=${sessionId}`, { method: 'POST' });
    if (res.state) renderState(res.state);
  };

  window.copyDashboardById = async function (did) {
    await fetchApi(`/api/dashboards/${did}/copy`, { method: 'POST' });
    await openDashboardsModal();
    await refreshDashboardsCount();
  };

  window.deleteDashboardById = async function (did) {
    if (confirm('Вы уверены, что хотите удалить этот дашборд?')) {
      await fetchApi(`/api/dashboards/${did}`, { method: 'DELETE' });
      await openDashboardsModal();
      await refreshDashboardsCount();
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
                <div class="audit-shield">🛡️</div>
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
