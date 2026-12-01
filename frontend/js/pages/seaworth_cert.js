(function () {
  "use strict";
  var PAGE = "seaworth_cert.js";
  var UI = window.DrydockUI;

  function lampClass(pass) {
    if (pass === true || pass === 1) { return "gate-green"; }
    if (pass === false || pass === 0) { return "gate-red"; }
    return "gate-gray";
  }
  function lampText(pass) {
    if (pass === true || pass === 1) { return "绿灯·可签发"; }
    if (pass === false || pass === 0) { return "红灯·闸拒"; }
    return "未知";
  }

  function loadCerts() {
    return UI.apiGet("/api/certificates").then(function (p) { return p.items || []; });
  }
  function loadBoard() {
    return UI.apiGet("/api/thickness-gate/board").then(function (p) { return p.items || []; });
  }

  function renderBoard(board) {
    var host = document.getElementById("gate-board");
    if (!host) { return; }
    var rows = board.map(function (b) {
      return {
        ship_id: b.ship_id,
        ship_name: b.ship_name,
        lamp: lampText(b.gate_pass),
        min_reading_mm: b.min_reading_mm == null ? "—" : b.min_reading_mm,
        min_allow_mm: b.min_allow_mm == null ? "—" : b.min_allow_mm,
        fail_points: b.fail_points,
        reject_reason: b.reject_reason || "",
        _pass: b.gate_pass
      };
    });
    UI.renderTable("gate-board", [
      { key: "ship_name", label: "船名" },
      {
        key: "lamp", label: "适航闸",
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
    host.querySelectorAll("tbody tr").forEach(function (tr, idx) {
      tr.classList.add("clickable-row");
      tr.addEventListener("click", function () { openDetail(rows[idx]); });
    });
  }

  function openDetail(row) {
    var host = document.getElementById("detail-card");
    if (!host) { return; }
    host.innerHTML = "";
    var card = document.createElement("div");
    card.className = "detail-card";

    var head = document.createElement("h3");
    head.textContent = "适航闸详情 · " + row.ship_name + "（船ID " + row.ship_id + "）";
    var close = document.createElement("button");
    close.className = "card-close";
    close.textContent = "关闭";
    close.addEventListener("click", function () { host.innerHTML = ""; });
    head.appendChild(close);
    card.appendChild(head);

    var lamp = document.createElement("div");
    lamp.className = "gate-summary-line";
    var span = document.createElement("span");
    span.className = "gate-lamp " + lampClass(row._pass);
    span.textContent = lampText(row._pass);
    lamp.appendChild(span);
    card.appendChild(lamp);

    if (row._pass === false || row._pass === 0) {
      var reason = document.createElement("div");
      reason.className = "gate-reason";
      reason.textContent = "拒因：" + (row.reject_reason || "测厚未达门槛，禁止签发正式适航证");
      card.appendChild(reason);
    } else {
      var ok = document.createElement("div");
      ok.className = "gate-ok-note";
      ok.textContent = "测厚门槛已通过，正式签发不会被闸拒。";
      card.appendChild(ok);
    }

    // 同窗：该船证书
    var list = document.createElement("div");
    list.className = "reading-context";
    var cap = document.createElement("p");
    cap.style.fontWeight = "600";
    cap.textContent = "证书列同窗对照";
    list.appendChild(cap);
    var table = document.createElement("table");
    table.className = "data-table";
    list.appendChild(table);
    card.appendChild(list);
    host.appendChild(card);

    loadCerts().then(function (items) {
      var mine = items.filter(function (c) { return String(c.ship_id) === String(row.ship_id); });
      var thead = document.createElement("thead");
      var hr = document.createElement("tr");
      ["证号", "状态", "签发作废原因", "备注"].forEach(function (t) {
        var th = document.createElement("th"); th.textContent = t; hr.appendChild(th);
      });
      thead.appendChild(hr); table.appendChild(thead);
      var tbody = document.createElement("tbody");
      if (!mine.length) {
        var empty = document.createElement("tr");
        var td = document.createElement("td");
        td.colSpan = 4; td.textContent = "暂无证书";
        empty.appendChild(td); tbody.appendChild(empty);
      }
      mine.forEach(function (c) {
        var tr = document.createElement("tr");
        [c.cert_no, c.status, c.void_reason || "", c.remarks || ""].forEach(function (v) {
          var t = document.createElement("td");
          t.textContent = v == null ? "" : String(v);
          tr.appendChild(t);
        });
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
    }).catch(function (err) { UI.flash(err.message || "证书加载失败", true); });
  }

  function renderCerts() {
    loadCerts().then(function (items) {
      UI.renderTable("data-table", [
        { key: "cert_no", label: "证号" },
        { key: "ship_name", label: "船名" },
        { key: "status", label: "状态" },
        { key: "issued_at", label: "签发时间" },
        { key: "void_reason", label: "作废旧因" },
        { key: "remarks", label: "备注" }
      ], items);
    }).catch(function (err) { UI.flash(err.message || "加载失败", true); });
  }

  function renderAll() {
    renderCerts();
    loadBoard().then(renderBoard).catch(function (err) { UI.flash(err.message || "闸板加载失败", true); });
  }

  function buildForms() {
    // 草案表单
    var draftHost = document.getElementById("draft-fields");
    if (draftHost) {
      draftHost.innerHTML = "";
      [["船舶ID", "ship_id", "number"], ["草案证号", "cert_no", "text"], ["备注", "remarks", "text"]]
        .forEach(function (f) {
          var lbl = document.createElement("label");
          lbl.textContent = f[0] + " ";
          var input = document.createElement("input");
          input.type = f[2]; input.name = f[1]; input.dataset.draftKey = f[1];
          lbl.appendChild(input); draftHost.appendChild(lbl);
        });
    }
    // 正式签发表单
    var issueHost = document.getElementById("issue-fields");
    if (issueHost) {
      issueHost.innerHTML = "";
      [["草案ID", "draft_id", "number"], ["正式证号", "cert_no", "text"]].forEach(function (f) {
        var lbl = document.createElement("label");
        lbl.textContent = f[0] + " ";
        var input = document.createElement("input");
        input.type = f[2]; input.name = f[1]; input.dataset.issueKey = f[1];
        lbl.appendChild(input); issueHost.appendChild(lbl);
      });
    }
  }

  document.getElementById("draft-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var body = {};
    document.querySelectorAll("[data-draft-key]").forEach(function (n) {
      body[n.dataset.draftKey] = n.type === "number" ? Number(n.value) : n.value;
    });
    UI.apiPost("/api/certificates/draft", body).then(function () {
      UI.flash("草案已建（未过测厚闸不得转正）", false);
      renderAll();
    }).catch(function (err) { UI.flash(err.message, true); });
  });

  document.getElementById("issue-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var draftId = "";
    var certNo = "";
    document.querySelectorAll("[data-issue-key]").forEach(function (n) {
      if (n.dataset.issueKey === "draft_id") { draftId = n.value; }
      if (n.dataset.issueKey === "cert_no") { certNo = n.value; }
    });
    UI.apiPost("/api/certificates/draft/" + encodeURIComponent(draftId) + "/issue", { cert_no: certNo })
      .then(function () {
        UI.flash("正式证已签发（测厚闸放行）", false);
        renderAll();
      })
      .catch(function (err) {
        // 中文拒因同窗高亮
        UI.flash(err.message, true);
        var bar = document.getElementById("flash-bar");
        if (bar) { bar.scrollIntoView({ behavior: "smooth", block: "center" }); }
        renderAll();
      });
  });

  document.addEventListener("DOMContentLoaded", function () {
    buildForms();
    renderAll();
  });
})();
