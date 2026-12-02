// Progressive enhancement only: every page works without JavaScript.
document.addEventListener("DOMContentLoaded", function () {
  // Show/hide fields that depend on a checkbox: <div data-show-if="checkbox_name">
  document.querySelectorAll("[data-show-if]").forEach(function (el) {
    var box = document.querySelector('input[name="' + el.dataset.showIf + '"]');
    if (!box) return;
    var sync = function () { el.style.display = box.checked ? "" : "none"; };
    box.addEventListener("change", sync); sync();
  });
  // Keep the chat scrolled to the newest message.
  var chat = document.querySelector(".chat");
  if (chat) chat.scrollTop = chat.scrollHeight;
  // Suggested question chips fill the question box.
  document.querySelectorAll("[data-ask]").forEach(function (b) {
    b.addEventListener("click", function () {
      var q = document.querySelector('textarea[name="question"]');
      if (q) { q.value = b.dataset.ask; q.form.submit(); }
    });
  });
  // Live repayment estimate on the apply page.
  var amt = document.querySelector("[data-estimate-amount]");
  if (amt) {
    var tenor = document.querySelector("[data-estimate-tenor]");
    var out = document.querySelector("[data-estimate-out]"), tot = document.querySelector("[data-estimate-total]");
    var rate = parseFloat(amt.dataset.rate || "9"), mor = parseInt(amt.dataset.moratorium || "0", 10);
    var calc = function () {
      var p = parseFloat((amt.value || "0").replace(/,/g, "")), n = parseInt(tenor.value || "60", 10) - mor, r = rate / 1200;
      if (!(p > 0) || !(n > 0)) { out.textContent = "—"; if (tot) tot.textContent = "—"; return; }
      var pay = r ? p * r / (1 - Math.pow(1 + r, -n)) : p / n;
      if (tot) { var total = pay * n + p * r * mor; tot.textContent = "J$" + Math.round(total).toLocaleString() + " (J$" + Math.round(total - p).toLocaleString() + " interest)"; }
      out.textContent = "J$" + Math.round(pay).toLocaleString() + " a month" + (mor ? " after " + mor + " months of interest only" : "");
    };
    amt.addEventListener("input", calc); tenor.addEventListener("input", calc); calc();
  }

  // Fit wizard: one short step at a time. Without JavaScript the whole form shows at once.
  var wiz = document.querySelector("[data-wizard]");
  if (wiz) {
    var steps = wiz.querySelectorAll(".step"), bar = document.querySelectorAll("[data-progress] li"), at = 0;
    var show = function (i) {
      at = i;
      steps.forEach(function (s, k) { s.classList.toggle("on", k === i); });
      bar.forEach(function (b, k) { b.classList.toggle("on", k === i); b.classList.toggle("done", k < i); });
      window.scrollTo(0, 0);
    };
    var valid = function () {
      var bad = Array.prototype.filter.call(steps[at].querySelectorAll("input,select,textarea"), function (el) { return !el.checkValidity(); });
      if (bad.length) { bad[0].reportValidity(); return false; }
      return true;
    };
    document.body.classList.add("wizard-on");
    wiz.querySelectorAll("[data-next]").forEach(function (b) { b.addEventListener("click", function () { if (valid()) show(at + 1); }); });
    wiz.querySelectorAll("[data-back]").forEach(function (b) { b.addEventListener("click", function () { show(at - 1); }); });
    show(0);

    // Save and resume on this device. ID numbers and files are never stored on the phone.
    var key = wiz.dataset.draft, skip = { csrf_token: 1, nin: 1, trn: 1, nids_card: 1 };
    var fields = function () { return Array.prototype.filter.call(wiz.elements, function (el) { return el.name && !skip[el.name] && el.type !== "file"; }); };
    try {
      var draft = JSON.parse(localStorage.getItem(key) || "null");
      if (draft && !wiz.querySelector("#name").value) {
        fields().forEach(function (el) {
          if (!(el.name in draft)) return;
          if (el.type === "checkbox") el.checked = !!draft[el.name];
          else if (el.type === "radio") el.checked = draft[el.name] === el.value;
          else el.value = draft[el.name];
        });
      }
    } catch (e) {}
    var saveDraft = function () {
      var d = {};
      fields().forEach(function (el) {
        if (el.type === "checkbox") d[el.name] = el.checked;
        else if (el.type === "radio") { if (el.checked) d[el.name] = el.value; }
        else d[el.name] = el.value;
      });
      try { localStorage.setItem(key, JSON.stringify(d)); } catch (e) {}
    };
    wiz.addEventListener("input", saveDraft); wiz.addEventListener("change", saveDraft);
    wiz.addEventListener("submit", function (ev) {
      if (!navigator.onLine) { ev.preventDefault(); saveDraft(); var o = document.querySelector("[data-offline]"); if (o) o.hidden = false; return; }
      try { localStorage.removeItem(key); } catch (e) {}
    });
    var off = document.querySelector("[data-offline]");
    var net = function () { if (off) off.hidden = navigator.onLine; };
    window.addEventListener("online", net); window.addEventListener("offline", net); net();

    // Show what is left over each month as people type.
    var num = function (n) { var el = wiz.querySelector('[name="' + n + '"]'); return el ? parseFloat((el.value || "0").replace(/[^0-9.]/g, "")) || 0 : 0; };
    var left = document.querySelector("[data-left]"), leftOut = document.querySelector("[data-left-out]");
    var calcLeft = function () {
      if (!left) return;
      var inflow = num("monthly_inflow"); left.hidden = !inflow;
      var v = inflow - num("monthly_outflow") - num("existing_debt_monthly");
      leftOut.textContent = (v < 0 ? "-J$" : "J$") + Math.abs(Math.round(v)).toLocaleString();
    };
    wiz.addEventListener("input", calcLeft); calcLeft();

    // Shrink ID card photos before upload, so they send on a weak connection.
    var file = wiz.querySelector("[data-shrink]");
    if (file && window.DataTransfer && window.createImageBitmap) {
      file.addEventListener("change", function () {
        var f = file.files[0];
        if (!f || !/^image\//.test(f.type) || f.size < 400000) return;
        createImageBitmap(f).then(function (img) {
          var k = Math.min(1, 1600 / Math.max(img.width, img.height)), c = document.createElement("canvas");
          c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
          c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
          c.toBlob(function (b) {
            if (!b) return;
            var dt = new DataTransfer(); dt.items.add(new File([b], "nids-card.jpg", { type: "image/jpeg" })); file.files = dt.files;
          }, "image/jpeg", 0.8);
        }).catch(function () {});
      });
    }
  }
});
