class MoeArchivePanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this.accounts = [];
    this.selected = "";
    this.loading = false;
    this.error = "";
    try {
      this.shiftPaymentPeriod = localStorage.getItem("moe_archive_shift_payment_period") === "true";
    } catch (error) {
      this.shiftPaymentPeriod = false;
    }
  }

  set hass(value) {
    this._hass = value;
    this.load();
  }

  set narrow(value) {
    this._narrow = value;
  }

  async load() {
    if (!this._hass || this.loading) return;
    this.loading = true;
    this.error = "";
    this.render();
    try {
      const result = await this._hass.callWS({ type: "moe_archive/dashboard" });
      this.accounts = result.accounts || [];
      if (!this.accounts.some((item) => item.entry_id === this.selected)) {
        this.selected = this.accounts.length ? this.accounts[0].entry_id : "";
      }
    } catch (error) {
      this.error = error.message || "Не удалось загрузить данные архива";
    } finally {
      this.loading = false;
      this.render();
    }
  }

  esc(value) {
    return String(value === null || value === undefined ? "—" : value)
      .replaceAll("&", "&amp;").replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;").replaceAll('"', "&quot;");
  }

  money(value) {
    if (value === null || value === undefined || value === "") return "—";
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) return this.esc(value);
    return new Intl.NumberFormat("ru-RU", {
      style: "currency", currency: "RUB", maximumFractionDigits: 2
    }).format(numeric);
  }

  number(value, suffix) {
    if (value === null || value === undefined) return "—";
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) return this.esc(value);
    return new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 3 }).format(numeric) + (suffix || "");
  }

  date(value) {
    if (!value) return "—";
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? this.esc(value) :
      parsed.toLocaleDateString("ru-RU");
  }

  metric(label, value, note) {
    return '<div class="metric"><div class="muted">' + this.esc(label) +
      '</div><div class="metric-value">' + this.esc(value) +
      '</div><div class="muted small">' + this.esc(note || "") + '</div></div>';
  }

  financeForChart(data) {
    const months = new Map();
    const monthOffset = (period, offset) => {
      const match = /^(\\d{4})-(\\d{2})$/.exec(period || "");
      if (!match) return period;
      const date = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1 + offset, 1));
      return date.getUTCFullYear() + "-" + String(date.getUTCMonth() + 1).padStart(2, "0");
    };
    const ensure = (period) => {
      if (!months.has(period)) months.set(period, { period, invoiced: null, payments: null });
      return months.get(period);
    };
    (data || []).forEach((item) => {
      const invoiceMonth = ensure(item.period);
      if (item.invoiced !== null && item.invoiced !== undefined) {
        invoiceMonth.invoiced = (invoiceMonth.invoiced || 0) + Number(item.invoiced);
      }
      if (item.payments !== null && item.payments !== undefined) {
        const paymentPeriod = this.shiftPaymentPeriod ? monthOffset(item.period, -1) : item.period;
        const paymentMonth = ensure(paymentPeriod);
        paymentMonth.payments = (paymentMonth.payments || 0) + Number(item.payments);
      }
    });
    return [...months.values()].sort((a, b) => a.period.localeCompare(b.period));
  }

  chart(data, keys, labels, suffix, monthYear = false) {
    if (!data || !data.length) return '<div class="empty">Пока недостаточно архивных данных для графика.</div>';
    const values = data.map((item) => keys.map((key) =>
      item[key] === null || item[key] === undefined ? null : Number(item[key])
    ));
    const max = Math.max(1, ...values.flat().filter((value) => value !== null));
    const width = 720;
    const height = 220;
    const left = 42;
    const bottom = 34;
    const top = 12;
    const plotHeight = height - top - bottom;
    const groupWidth = (width - left - 12) / data.length;
    const barWidth = Math.min(24, groupWidth / (keys.length + 1));
    let bars = "";
    data.forEach((item, index) => {
      const center = left + index * groupWidth + groupWidth / 2;
      keys.forEach((key, seriesIndex) => {
        const value = values[index][seriesIndex];
        if (value === null) return;
        const barHeight = value / max * plotHeight;
        const x = center + (seriesIndex - (keys.length - 1) / 2) * (barWidth + 3) - barWidth / 2;
        const y = top + plotHeight - barHeight;
        bars += '<rect x="' + x.toFixed(1) + '" y="' + y.toFixed(1) +
          '" width="' + barWidth.toFixed(1) + '" height="' + Math.max(0, barHeight).toFixed(1) +
          '" rx="3" fill="var(--chart-color-' + (seriesIndex + 1) + ', var(--primary-color))"><title>' +
          this.esc(labels[seriesIndex]) + ': ' + this.esc(value.toFixed(2)) + this.esc(suffix || "") +
          '</title></rect>';
      });
      bars += '<text x="' + center.toFixed(1) + '" y="' + (height - 10) +
        '" text-anchor="middle" fill="var(--secondary-text-color)" font-size="11">' +
        this.esc(monthYear && /^\\d{4}-\\d{2}$/.test(item.period) ?
          item.period.slice(5) + "." + item.period.slice(0, 4) : item.period.slice(5)) + '</text>';
    });
    let grid = "";
    for (let i = 0; i <= 4; i++) {
      const y = top + plotHeight - i * plotHeight / 4;
      grid += '<line x1="' + left + '" x2="' + (width - 8) + '" y1="' + y +
        '" y2="' + y + '" stroke="var(--divider-color)" stroke-dasharray="3 4"/>';
      grid += '<text x="' + (left - 7) + '" y="' + (y + 4) +
        '" text-anchor="end" fill="var(--secondary-text-color)" font-size="10">' +
        this.esc((max * i / 4).toFixed(0)) + '</text>';
    }
    const legend = labels.map((label, index) =>
      '<span class="legend"><i style="background:var(--chart-color-' + (index + 1) +
      ', var(--primary-color))"></i>' + this.esc(label) + '</span>').join("");
    return '<div class="chart-wrap"><svg viewBox="0 0 ' + width + ' ' + height +
      '" role="img">' + grid + bars + '</svg><div class="legend-row">' + legend + '</div></div>';
  }

  table(headers, rows, emptyText) {
    if (!rows || !rows.length) return '<div class="empty">' + this.esc(emptyText) + '</div>';
    return '<div class="table-wrap"><table><thead><tr>' +
      headers.map((header) => '<th>' + this.esc(header) + '</th>').join("") +
      '</tr></thead><tbody>' + rows.map((row) =>
        '<tr>' + row.map((cell) => '<td>' + this.esc(cell) + '</td>').join("") + '</tr>'
      ).join("") + '</tbody></table></div>';
  }

  render() {
    const account = this.accounts.find((item) => item.entry_id === this.selected);
    const style = '<style>' +
      ':host{display:block;color:var(--primary-text-color);font-family:var(--paper-font-body1_-_font-family,Roboto, sans-serif);--chart-color-1:var(--info-color);--chart-color-2:var(--success-color)}' +
      '.page{max-width:1440px;margin:0 auto;padding:24px;box-sizing:border-box}' +
      '.top{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:20px}' +
      'h1{font-size:26px;font-weight:500;margin:0}h2{font-size:18px;font-weight:500;margin:0 0 16px}' +
      '.muted{color:var(--secondary-text-color)}.small{font-size:12px;margin-top:5px}' +
      '.controls{display:flex;gap:10px;align-items:center}select,button{font:inherit;color:var(--primary-text-color);background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:8px;padding:10px 12px}' +
      'button{cursor:pointer}button[disabled]{opacity:.5;cursor:default}' +
      '.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:18px}' +
      '.metric,.section,.meter{background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:12px;padding:16px;min-width:0}' +
      '.metric-value{font-size:23px;font-weight:600;margin-top:8px;overflow-wrap:anywhere}' +
      '.section{margin-bottom:16px}.section-head{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:14px}' +
      '.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}.meters{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}' +
      '.meter-name{font-weight:600}.meter-reading{font-size:22px;margin:8px 0}.tag{display:inline-block;border-radius:20px;padding:4px 9px;background:var(--secondary-background-color);font-size:12px}' +
      '.chart-wrap svg{width:100%;height:auto;display:block}.legend-row{display:flex;gap:18px;flex-wrap:wrap;margin:8px 0 0 42px}.legend{font-size:12px;color:var(--secondary-text-color)}.legend i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px}.chart-option{display:flex;align-items:center;gap:8px;font-size:14px;color:var(--secondary-text-color);margin:0 0 14px}.chart-option input{width:16px;height:16px;accent-color:var(--primary-color)}' +
      '.table-wrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:10px 8px;border-bottom:1px solid var(--divider-color);white-space:nowrap}th{color:var(--secondary-text-color);font-weight:500}' +
      '.empty{padding:18px;color:var(--secondary-text-color);text-align:center;background:var(--secondary-background-color);border-radius:8px}' +
      '.alert{padding:12px 14px;border-radius:8px;background:var(--warning-color);color:var(--text-primary-color);margin-bottom:16px}' +
      '.error{padding:14px;background:var(--error-color);border-radius:8px;margin:14px 0}' +
      '@media(max-width:900px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.meters{grid-template-columns:repeat(2,minmax(0,1fr))}}' +
      '@media(max-width:600px){.page{padding:14px}.two{grid-template-columns:1fr}.metric-value{font-size:19px}.top{align-items:flex-start}}' +
      '</style>';

    if (this.loading && !this.accounts.length) {
      this.shadowRoot.innerHTML = style + '<div class="page"><h1>МосОблЕИРЦ</h1><p class="muted">Загрузка архива…</p></div>';
      return;
    }
    if (this.error) {
      this.shadowRoot.innerHTML = style + '<div class="page"><h1>МосОблЕИРЦ</h1><div class="error">' +
        this.esc(this.error) + '</div><button id="refresh">Повторить</button></div>';
      this.shadowRoot.querySelector("#refresh").addEventListener("click", () => this.load());
      return;
    }
    if (!account) {
      this.shadowRoot.innerHTML = style + '<div class="page"><h1>МосОблЕИРЦ</h1><div class="empty">Добавь и настрой интеграцию MOE Archive в разделе «Устройства и службы».</div></div>';
      return;
    }

    const balance = account.balance === null || account.balance === undefined ? "—" : this.money(account.balance);
    const invoice = account.last_invoice;
    const payment = account.last_payment;
    const invoiceTotal = invoice ? this.money(invoice.total) : "—";
    const paymentAmount = payment ? this.money(payment.amount) : "—";
    const meterCards = (account.meters || []).map((meter) =>
      '<div class="meter"><div class="meter-name">' + this.esc(meter.category) +
      ' · ' + this.esc(meter.meter_code) + '</div><div class="meter-reading">' +
      this.esc(this.number(meter.reading)) + '</div><div class="muted small">Показание: ' +
      this.esc(this.date(meter.reading_date)) + '</div><div class="muted small">Период передачи: ' +
      this.esc(this.date(meter.submission_period_start)) + ' — ' +
      this.esc(this.date(meter.submission_period_end)) + '</div><div class="muted small">Осталось дней: ' +
      this.esc(meter.remaining_days) + '</div></div>'
    ).join("");
    const invoiceRows = (account.invoices || []).slice(0, 24).map((item) => [
      item.period, this.money(item.total), this.money(item.charged),
      this.money(item.paid), item.invoice_id
    ]);
    const paymentRows = (account.payments || []).slice(0, 24).map((item) => [
      this.date(item.paid_at), this.money(item.amount), item.agent, item.status
    ]);
    const anomalyRows = (account.anomalies || []).map((item) => [
      item.period, item.meter_code, this.number(item.previous_reading),
      this.number(item.reading), this.number(item.difference)
    ]);

    let html = style + '<div class="page"><div class="top"><div><h1>Архив МосОблЕИРЦ</h1><div class="muted">' +
      this.esc(account.address || account.title) + ' · Лицевой счёт ' + this.esc(account.account_code) +
      '</div></div><div class="controls">';
    if (this.accounts.length > 1) {
      html += '<select id="account-select">' + this.accounts.map((item) =>
        '<option value="' + this.esc(item.entry_id) + '"' +
        (item.entry_id === this.selected ? " selected" : "") + '>' +
        this.esc(item.title) + '</option>').join("") + '</select>';
    }
    html += '<button id="refresh"' + (this.loading ? ' disabled' : '') + '>Обновить</button></div></div>';

    if (account.reminder) {
      html += '<div class="alert">Не забудь отправить показания счётчиков. Период передачи: ' +
        this.esc(this.date(account.submission_period_start)) + ' — ' +
        this.esc(this.date(account.submission_period_end)) + '.</div>';
    }
    if (account.anomalies && account.anomalies.length) {
      html += '<div class="alert">Обнаружено уменьшение показания одного или нескольких счётчиков. Отрицательный расход не учитывается.</div>';
    }

    html += '<div class="grid">' +
      this.metric("Текущая задолженность", balance, "по данным исходной интеграции") +
      this.metric("Последняя квитанция", invoiceTotal, invoice ? invoice.period : "нет данных") +
      this.metric("Последний платёж", paymentAmount, payment ? this.date(payment.paid_at) : "нет данных") +
      this.metric("Неоплаченная квитанция", account.unpaid_invoice ? "Есть" : "Нет", invoice ? "по последней квитанции" : "нет данных") +
      '</div>';

    html += '<div class="two"><section class="section"><h2>Финансы за ' +
      new Date().getFullYear() + ' год</h2><div class="grid" style="grid-template-columns:repeat(2,minmax(0,1fr));margin:0">' +
      this.metric("Начислено", this.money(account.year_total_invoices)) +
      this.metric("Оплачено", this.money(account.year_total_payments)) +
      this.metric("Средняя квитанция", this.money(account.average_invoice)) +
      '</div><p class="muted small">Самый дорогой месяц: ' +
      (account.highest_invoice ? this.esc(account.highest_invoice.period) + ' · ' + this.money(account.highest_invoice.total) : "нет данных") +
      '</p></section><section class="section"><h2>Последняя квитанция и платёж</h2>' +
      '<div class="table-wrap"><table><tbody><tr><th>Период</th><td>' + this.esc(invoice ? invoice.period : "—") +
      '</td></tr><tr><th>Всего к оплате</th><td>' + this.esc(invoiceTotal) +
      '</td></tr><tr><th>Начислено за услуги</th><td>' + this.esc(invoice ? this.money(invoice.charged) : "—") +
      '</td></tr><tr><th>Оплачено</th><td>' + this.esc(invoice ? this.money(invoice.paid) : "—") +
      '</td></tr><tr><th>Перерасчёты</th><td>' + this.esc(invoice ? this.money(invoice.recalculations) : "—") +
      '</td></tr><tr><th>Пени</th><td>' + this.esc(invoice ? this.money(invoice.penalty) : "—") +
      '</td></tr><tr><th>Платёжный агент</th><td>' + this.esc(payment ? payment.agent : "—") +
      '</td></tr></tbody></table></div></section></div>';

    html += '<section class="section"><div class="section-head"><h2>Начисления и платежи</h2></div>' +
      '<label class="chart-option"><input id="shift-payment-period" type="checkbox"' +
      (this.shiftPaymentPeriod ? ' checked' : '') +
      '>Сместить период оплаты на месяц назад</label>' +
      this.chart(this.financeForChart(account.finance || []).slice(-12), ["invoiced", "payments"], ["Начислено", "Платежи"], " ₽", true) +
      '</section>';

    html += '<section class="section"><div class="section-head"><h2>Водосчётчики</h2><span class="tag">4 прибора</span></div><div class="meters">' +
      (meterCards || '<div class="empty">Показания пока не обнаружены.</div>') + '</div><div class="grid" style="margin-top:12px">' +
      this.metric("Средний расход ГВС за 6 мес.", this.number(account.average_hot_water_6m, " м³")) +
      this.metric("Средний расход ХВС за 6 мес.", this.number(account.average_cold_water_6m, " м³")) +
      this.metric("Средний расход ГВС за 12 мес.", this.number(account.average_hot_water_12m, " м³")) +
      this.metric("Средний расход ХВС за 12 мес.", this.number(account.average_cold_water_12m, " м³")) +
      this.metric("Изменение ГВС к прошлому месяцу", this.number(account.water_comparison && account.water_comparison.hot_water ? account.water_comparison.hot_water.difference : null, " м³")) +
      this.metric("Изменение ХВС к прошлому месяцу", this.number(account.water_comparison && account.water_comparison.cold_water ? account.water_comparison.cold_water.difference : null, " м³")) +
      '</div></section>';

    html += '<section class="section"><h2>Помесячный расход воды</h2>' +
      this.chart((account.usage || []).slice(-12), ["hot_water", "cold_water"], ["ГВС", "ХВС"], " м³") +
      '<div class="muted small">Расход рассчитывается как разница между соседними достоверными показаниями. Если показание уменьшилось, период отмечается как аномалия; если новых показаний нет, расход не подменяется нулём.</div></section>';

    html += '<div class="two"><section class="section"><h2>История квитанций</h2>' +
      this.table(["Период", "К оплате", "Начислено", "Оплачено", "ID"], invoiceRows, "Квитанции ещё не архивированы.") +
      '</section><section class="section"><h2>История платежей</h2>' +
      this.table(["Дата", "Сумма", "Агент", "Статус"], paymentRows, "Платежи ещё не архивированы.") +
      '</section></div>';

    html += '<section class="section"><h2>Аномалии показаний</h2>' +
      this.table(["Период", "Счётчик", "Предыдущее", "Текущее", "Изменение"], anomalyRows, "Аномалий показаний нет.") +
      '</section><div class="muted small">Последнее успешное обнаружение данных: ' +
      this.esc(this.date(account.last_update)) + ' · В архиве: ' +
      this.esc(account.counts.invoices) + ' квитанций, ' +
      this.esc(account.counts.payments) + ' платежей, ' +
      this.esc(account.counts.meter_readings) + ' показаний.</div></div>';

    this.shadowRoot.innerHTML = html;
    const refresh = this.shadowRoot.querySelector("#refresh");
    if (refresh) refresh.addEventListener("click", () => this.load());
    const shiftPayment = this.shadowRoot.querySelector("#shift-payment-period");
    if (shiftPayment) shiftPayment.addEventListener("change", (event) => {
      this.shiftPaymentPeriod = event.target.checked;
      try {
        localStorage.setItem("moe_archive_shift_payment_period", String(this.shiftPaymentPeriod));
      } catch (error) {
      }
      this.render();
    });
    const selector = this.shadowRoot.querySelector("#account-select");
    if (selector) selector.addEventListener("change", (event) => {
      this.selected = event.target.value;
      this.render();
    });
  }
}

if (!customElements.get("moe-archive-panel")) {
  customElements.define("moe-archive-panel", MoeArchivePanel);
}
