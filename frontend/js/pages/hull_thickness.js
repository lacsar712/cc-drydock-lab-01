(function () {
  "use strict";
  var PAGE = "hull_thickness.js";
  var UI = window.DrydockUI;

  function lampClass(pass) {
    if (pass === true || pass === 1) { return "gate-green"; }
    if (pass === false || pass === 0) { return "gate-red"; }
    return "gate-gray";
  }
  function lampText(pass) {
    if (pass === true || pass === 1) { return "绿灯·可通行"; }
    if (pass === false || pass === 0) { return "红灯·闸拒"; }
    return "未知";
  }

  function loadReadings() {
    return UI.apiGet("/api/thickness").then(function (payload) { return payload.items || []; });
  }
  function loadBoard() {
    return UI.apiGet("/api/thickness-gate/board").then(function (payload) { return payload.items || []; });
  }
  function loadSnapshots(shipId) {
    return UI.apiGet("/api/thickness-gate/snapshots?ship_id=" + encodeURIComponent(shipId))
      .then(function (payload) { return payload.items || []; });
  }

  function renderBoard(board) {
    var host = document.getElementById("gate-board");
    if (!host) { return; }
    host.innerHTML = "";
    var rows = board.map(function (b) {
      return {
        ship_id: b.ship_id,
        ship_name: b.ship_name,
        lamp: lampText(b.gate_pass),
        fail_points: b.fail_points,
        min_reading_mm: b.min_reading_mm == null ? "—" : b.min_reading_mm,
        min_allow_mm: b.min_allow_mm == null ? "—" : b.min_allow_mm,
        reject_reason: b.reject_reason || "",
        _pass: b.gate_pass
      };
    });
    UI.renderTable("gate-board", [
      { key: "ship_name", label: "船名" },
      {
        key: "lamp",
        label: "适航闸",
        render: function (v, row) {
          var span = document.createElement("span");
          span.className = "gate-lamp " + lampClass(row._pass);
          span.textContent = v;
          return span;
        }
      },
      { key: "min_reading_mm", label: "最小读数mm" },
      { key: "min_allow_mm", label: "门槛mm" },
      { key: "fail_points", label: "未达标点数" },
      { key: "reject_reason", label: "中文拒因" }
    ], rows);
    // 行可点击 → 详情卡片
    host.querySelectorAll("tbody tr").forEach(function (tr, idx) {
      tr.classList.add("clickable-row");
      tr.addEventListener("click", function () { openDetail(rows[idx]); });
    });
  }

  function openDetail(row) {
    var host = document.getElementById("detail-card");
    if (!host) { return; }
    var card = document.createElement("div");
    card.className = "detail-card";
    var head = document.createElement("h3");
    head.textContent = "闸详情 · " + row.ship_name + "（船ID " + row.ship_id + "）";
    var close = document.createElement("button");
    close.className = "card-close";
    close.textContent = "关闭";
    close.addEventListener("click", function () { host.innerHTML = ""; });
    head.appendChild(close);
    card.appendChild(head);

    var dl = document.createElement("dl");
    [
      ["闸状态", lampText(row._pass)],
      ["最小读数", row.min_reading_mm == null || row.min_reading_mm === "—" ? "—" : row.min_reading_mm + " mm"],
      ["门槛", row.min_allow_mm == null || row.min_allow_mm === "—" ? "—" : row.min_allow_mm + " mm"],
      ["未达标点数", String(row.fail_points)]
    ].forEach(function (pair) {
      var dt = document.createElement("dt"); dt.textContent = pair[0];
      var dd = document.createElement("dd"); dd.textContent = pair[1];
      dl.appendChild(dt); dl.appendChild(dd);
    });
    card.appendChild(dl);

    if (row._pass === false || row._pass === 0) {
      var reason = document.createElement("div");
      reason.className = "gate-reason";
      reason.textContent = "拒因：" + (row.reject_reason || "测厚未达门槛，禁止签发正式适航证");
      card.appendChild(reason);
    } else {
      var ok = document.createElement("div");
      ok.className = "gate-ok-note";
      ok.textContent = "测厚门槛已通过，可进入适航正式签发。";
      card.appendChild(ok);
    }

    // 同窗对照：该船测厚明细
    var ctx = document.createElement("div");
    ctx.className = "reading-context";
    var cap = document.createElement("p");
    cap.style.fontWeight = "600";
    cap.textContent = "测厚列同窗对照";
    ctx.appendChild(cap);
    var table = document.createElement("table");
    table.className = "data-table";
    ctx.appendChild(table);
    card.appendChild(ctx);

    host.innerHTML = "";
    host.appendChild(card);

    loadReadings().then(function (items) {
      var mine = items.filter(function (r) { return String(r.ship_id) === String(row.ship_id); });
      UI.renderTable ? null : null;
      var thead = document.createElement("thead");
      var hr = document.createElement("tr");
      ["测区", "舷侧", "读数mm", "门槛mm", "判定"].forEach(function (t) {
        var th = document.createElement("th"); th.textContent = t; hr.appendChild(th);
      });
      thead.appendChild(hr); table.appendChild(thead);
      var tbody = document.createElement("tbody");
      mine.forEach(function (r) {
        var tr = document.createElement("tr");
        [r.zone_code, r.plate_side, r.reading_mm, r.min_allow_mm, r.verdict].forEach(function (v, ci) {
          var td = document.createElement("td");
          if (ci === 4) { td.className = "verdict-" + v; }
          td.textContent = v == null ? "" : String(v);
          tr.appendChild(td);
        });
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
    }).catch(function (err) { UI.flash(err.message || "测厚明细加载失败", true); });
  }

  function renderReadings() {
    loadReadings().then(function (items) {
      UI.renderTable("data-table", [
        { key: "ship_name", label: "船名" },
        { key: "zone_code", label: "测区" },
        { key: "plate_side", label: "舷侧" },
        { key: "reading_mm", label: "读数mm" },
        { key: "min_allow_mm", label: "门槛mm" },
        {
          key: "verdict",
          label: "判定",
          render: function (v) {
            var span = document.createElement("span");
            span.className = "verdict-" + v;
            span.textContent = v;
            return span;
          }
        }
      ], items);
    }).catch(function (err) { UI.flash(err.message || "加载失败", true); });
  }

  function renderAll() {
    renderReadings();
    loadBoard().then(renderBoard).catch(function (err) { UI.flash(err.message || "闸板加载失败", true); });
  }

  function buildForm() {
    var host = document.getElementById("form-fields");
    if (!host) { return; }
    host.innerHTML = "";
    [
      ["船舶ID", "ship_id", "number"], ["测区编码", "zone_code", "text"],
      ["舷侧", "plate_side", "text"], ["测厚读数", "reading_mm", "number"],
      ["最小板厚", "min_allow_mm", "number"]
    ].forEach(function (f) {
      var lbl = document.createElement("label");
      lbl.textContent = f[0] + " ";
      var input = document.createElement("input");
      input.type = f[2]; input.name = f[1]; input.dataset.key = f[1];
      lbl.appendChild(input); host.appendChild(lbl);
    });
  }
  function readForm() {
    var data = {};
    document.querySelectorAll("#action-form [data-key]").forEach(function (node) {
      data[node.dataset.key] = node.type === "number" ? Number(node.value) : node.value;
    });
    return data;
  }
  document.getElementById("action-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    UI.apiPost("/api/thickness", readForm()).then(function () {
      UI.flash("已写入测厚主表，适航闸已联动重评", false);
      renderAll();
    }).catch(function (err) { UI.flash(err.message, true); });
  });
  document.addEventListener("DOMContentLoaded", function () {
    buildForm();
    renderAll();
  });
})();
