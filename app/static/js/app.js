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
    var tierOut = document.querySelector("[data-tier-out]"), toJmd = parseFloat(amt.dataset.toJmd || "1"), tierList = [];
    try { tierList = JSON.parse(amt.dataset.tiers || "[]"); } catch (e) {}
    var sym = amt.dataset.symbol || "$", rate = parseFloat(amt.dataset.rate || "9"), mor = parseInt(amt.dataset.moratorium || "0", 10);
    var calc = function () {
      var p = parseFloat((amt.value || "0").replace(/,/g, "")), n = parseInt(tenor.value || "60", 10) - mor, r = rate / 1200;
      if (!(p > 0) || !(n > 0)) { out.textContent = "—"; if (tot) tot.textContent = "—"; return; }
      var pay = r ? p * r / (1 - Math.pow(1 + r, -n)) : p / n;
      if (tierOut) { var jmd = p * toJmd, tr = tierList.filter(function (x) { return x.max_jmd === null || jmd <= x.max_jmd; })[0]; tierOut.textContent = tr ? tr.label + (tr.auto ? " (automatic if all checks pass)" : ", by a facilitation officer") : "—"; }
      if (tot) { var total = pay * n + p * r * mor; tot.textContent = sym + Math.round(total).toLocaleString() + " (" + sym + Math.round(total - p).toLocaleString() + " interest)"; }
      out.textContent = sym + Math.round(pay).toLocaleString() + " a month" + (mor ? " after " + mor + " months of interest only" : "");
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
    var ckey = function (el) { return el.value && el.value !== "true" && el.value !== "on" ? el.name + ":" + el.value : el.name; };
    var fields = function () { return Array.prototype.filter.call(wiz.elements, function (el) { return el.name && !skip[el.name] && el.type !== "file"; }); };
    try {
      var draft = JSON.parse(localStorage.getItem(key) || "null");
      if (draft && !wiz.querySelector("#name").value) {
        fields().forEach(function (el) {
          if (el.type === "checkbox") { if (ckey(el) in draft) el.checked = !!draft[ckey(el)]; return; }
          if (!(el.name in draft)) return;
          else if (el.type === "radio") el.checked = draft[el.name] === el.value;
          else el.value = draft[el.name];
        });
      }
    } catch (e) {}
    var pre = wiz.dataset.preselect && wiz.querySelector('input[name="funding_purposes"][value="' + wiz.dataset.preselect + '"]');
    if (pre) pre.checked = true;
    var saveDraft = function () {
      var d = {};
      fields().forEach(function (el) {
        if (el.type === "checkbox") d[ckey(el)] = el.checked;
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
      var s = (wiz.querySelector("[data-money]") || {}).placeholder || "$"; leftOut.textContent = (v < 0 ? "-" : "") + s + Math.abs(Math.round(v)).toLocaleString();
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

  // Business location: built-in Jamaica map (no network), "use my location", or Google Maps when a key is set.
  var loc = document.querySelector("[data-location]");
  if (loc) {
    var B = { w0: -78.45, w1: -76.10, n0: 18.60, n1: 17.65, W: 470, H: 199 };
    var form = loc.closest("form"), latIn = form.querySelector("[name=location_lat]"), lngIn = form.querySelector("[name=location_lng]");
    var status = loc.querySelector("[data-loc-status]"), jmap = loc.querySelector("[data-jmap]"), pinG = loc.querySelector("[data-pin]");
    var parishes = {}; try { parishes = JSON.parse(loc.dataset.parishes || "{}"); } catch (e) {}
    var NS = "http://www.w3.org/2000/svg", gmarker = null;
    var toXY = function (lat, lng) { return [(lng - B.w0) / (B.w1 - B.w0) * B.W, (B.n0 - lat) / (B.n0 - B.n1) * B.H]; };
    var inJamaica = function (lat, lng) { return lat >= 17.5 && lat <= 18.7 && lng >= -78.6 && lng <= -76.0; };
    var towns = loc.querySelector("[data-towns]");
    Object.keys(parishes).forEach(function (name) {
      var p = toXY(parishes[name][0], parishes[name][1]), c = document.createElementNS(NS, "circle");
      c.setAttribute("cx", p[0]); c.setAttribute("cy", p[1]); c.setAttribute("r", 2.5); c.setAttribute("fill", "#3C8D4F"); towns.appendChild(c);
    });
    var nearestParish = function (lat, lng) {
      var best = null, bd = 1e9;
      Object.keys(parishes).forEach(function (n) { var d = Math.pow(parishes[n][0] - lat, 2) + Math.pow((parishes[n][1] - lng) * 0.95, 2); if (d < bd) { bd = d; best = n; } });
      return best;
    };
    var setPin = function (lat, lng, from) {
      if (!inJamaica(lat, lng)) { status.textContent = loc.dataset.outside || "That spot is outside Jamaica."; return; }
      latIn.value = lat.toFixed(6); lngIn.value = lng.toFixed(6);
      var p = toXY(lat, lng);
      pinG.innerHTML = '<g transform="translate(' + p[0] + " " + p[1] + ')"><path d="M0 0 C-9 -12 -9 -22 0 -26 C9 -22 9 -12 0 0Z" fill="#C2552F" stroke="#fff" stroke-width="2"/><circle cy="-17" r="3.5" fill="#fff"/></g>';
      var parish = nearestParish(lat, lng), sel = form.querySelector("[name=parish]");
      if (parish && sel && from !== "load") sel.value = parish;
      status.textContent = "📍 " + lat.toFixed(4) + ", " + lng.toFixed(4) + (parish ? " · " + parish : "");
      if (gmarker) gmarker.setPosition({ lat: lat, lng: lng });
      form.dispatchEvent(new Event("change"));
    };
    if (latIn.value && lngIn.value) setPin(parseFloat(latIn.value), parseFloat(lngIn.value), "load");
    jmap.addEventListener("click", function (ev) {
      var r = jmap.getBoundingClientRect(), x = (ev.clientX - r.left) / r.width * B.W, y = (ev.clientY - r.top) / r.height * B.H;
      setPin(B.n0 - y / B.H * (B.n0 - B.n1), B.w0 + x / B.W * (B.w1 - B.w0));
    });
    var locate = loc.querySelector("[data-locate]");
    if (locate) locate.addEventListener("click", function () {
      if (!navigator.geolocation) { status.textContent = loc.dataset.denied; return; }
      locate.disabled = true;
      navigator.geolocation.getCurrentPosition(function (p) { locate.disabled = false; setPin(p.coords.latitude, p.coords.longitude); },
        function () { locate.disabled = false; status.textContent = loc.dataset.denied || "Couldn't get your location. Tap the map instead."; },
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
    });
    // Google Maps loads only when asked, so the page stays light on a weak signal.
    var gbtn = loc.querySelector("[data-gmap-open]"), gdiv = loc.querySelector("[data-gmap]");
    if (gbtn && loc.dataset.mapsKey) gbtn.addEventListener("click", function () {
      gbtn.disabled = true; gdiv.hidden = false; jmap.style.display = "none";
      window.__ffMapReady = function () {
        var start = latIn.value ? { lat: +latIn.value, lng: +lngIn.value } : { lat: 18.11, lng: -77.30 };
        var map = new google.maps.Map(gdiv, { center: start, zoom: latIn.value ? 15 : 8, mapTypeControl: false, streetViewControl: false });
        gmarker = new google.maps.Marker({ position: start, map: map, draggable: true });
        map.addListener("click", function (e) { setPin(e.latLng.lat(), e.latLng.lng()); });
        gmarker.addListener("dragend", function (e) { setPin(e.latLng.lat(), e.latLng.lng()); });
        // Address search (Places API, New), limited to Jamaica. Picking a result moves the pin there.
        var box = loc.querySelector("[data-gsearch]"), P = google.maps.places;
        var jump = function (ll) { if (!ll) return; map.setCenter(ll); map.setZoom(17); gmarker.setPosition(ll); setPin(ll.lat(), ll.lng()); };
        if (box && P && P.PlaceAutocompleteElement) {
          var ac = new P.PlaceAutocompleteElement({ includedRegionCodes: ["jm"] });
          ac.setAttribute("placeholder", box.dataset.placeholder || "");
          box.appendChild(ac); box.hidden = false;
          ac.addEventListener("gmp-select", function (ev) {
            var place = ev.placePrediction.toPlace();
            place.fetchFields({ fields: ["location"] }).then(function () { jump(place.location); });
          });
        } else if (box && P && P.Autocomplete) {
          var inp = document.createElement("input"); inp.type = "text"; inp.placeholder = box.dataset.placeholder || "";
          box.appendChild(inp); box.hidden = false;
          var legacy = new P.Autocomplete(inp, { componentRestrictions: { country: "jm" }, fields: ["geometry"] });
          legacy.addListener("place_changed", function () { var g = legacy.getPlace().geometry; jump(g && g.location); });
        }
      };
      var sc = document.createElement("script");
      sc.src = "https://maps.googleapis.com/maps/api/js?key=" + encodeURIComponent(loc.dataset.mapsKey) + "&libraries=places&region=JM&callback=__ffMapReady&loading=async";
      sc.async = true; sc.onerror = function () { gdiv.hidden = true; jmap.style.display = ""; status.textContent = "Google Maps didn't load. Use the map below."; };
      document.head.appendChild(sc);
    });
  }
});

// Wallet: show only the fields for the chosen way to send; "Find a bank near me" uses the phone's location if allowed.
(function () {
  var way = document.querySelector("[data-sendway]");
  if (!way) return;
  var form = way.closest("form");
  var sync = function () {
    var k = (form.querySelector('input[name="kind"]:checked') || {}).value || "transfer_out";
    form.querySelectorAll("[data-for]").forEach(function (box) {
      var on = box.dataset.for.split(" ").indexOf(k) >= 0;
      box.hidden = !on;
      box.querySelectorAll("input,select").forEach(function (el) { el.disabled = !on; });
    });
    var acct = form.querySelector("#account"); if (acct) acct.required = (k === "transfer_out" || k === "supplier_payment");
    var ph = form.querySelector("#phone"); if (ph) ph.required = (k === "jamdex");
    var pk = form.querySelector("#pickup"); if (pk) pk.required = (k === "prepaid_card");
  };
  way.addEventListener("change", sync); sync();
  var near = document.querySelector("[data-nearme]");
  if (near && navigator.geolocation) near.addEventListener("click", function (ev) {
    ev.preventDefault();
    var fallback = near.href, done = false, tab = window.open("", "_blank");
    if (tab) tab.opener = null;
    var go = function (url) { if (done) return; done = true; if (tab) tab.location.href = url; else location.href = url; };
    navigator.geolocation.getCurrentPosition(function (p) {
      go("https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent("bank near " + p.coords.latitude.toFixed(4) + "," + p.coords.longitude.toFixed(4)));
    }, function () { go(fallback); }, { timeout: 6000, maximumAge: 600000 });
    setTimeout(function () { go(fallback); }, 7000);
  });
})();

// Wallet split: live total, what's left, and "send the rest to my bank".
(function () {
  var f = document.querySelector("[data-split]");
  if (!f) return;
  var num = function (v) { var n = parseFloat(String(v || "").replace(/[^0-9.]/g, "")); return isNaN(n) ? 0 : n; };
  var bal = num(f.dataset.balance), sym = (f.querySelector("[data-amt]").placeholder || "").replace(/\s*0$/, "");
  var money = function (n) { return sym + " " + n.toLocaleString(undefined, { maximumFractionDigits: 2 }); };
  var sync = function () {
    var rest = f.querySelector("[data-rest]").checked, bank = f.querySelector("[data-bankamt]"), others = 0;
    f.querySelectorAll("[data-amt]").forEach(function (el) { if (el !== bank) others += num(el.value); });
    bank.readOnly = rest; if (rest) bank.value = Math.max(bal - others, 0).toFixed(2);
    var alloc = others + num(bank.value), left = bal - alloc;
    f.querySelector("[data-alloc]").textContent = money(alloc);
    f.querySelector("[data-left]").textContent = money(left);
    var bar = f.querySelector("[data-sbar]"); bar.style.width = Math.min(100, bal ? alloc / bal * 100 : 0) + "%";
    bar.parentNode.classList.toggle("over", left < -0.005);
  };
  f.addEventListener("input", sync); f.addEventListener("change", sync); sync();
})();

// Repayment calculator: same maths as the lender's schedule (interest-only months, then equal payments).
(function () {
  var c = document.querySelector("[data-calc]");
  if (!c) return;
  var v = function (k) { var n = parseFloat(String(c.querySelector('[data-c="' + k + '"]').value || "").replace(/[^0-9.]/g, "")); return isNaN(n) ? 0 : n; };
  var sym = (document.querySelector('[data-c="amt"]').closest(".field").querySelector("label").textContent.match(/\(([^)]*)\)/) || [, ""])[1];
  var fmt = function (n) { return sym + " " + n.toLocaleString(undefined, { maximumFractionDigits: 0 }); };
  var out = function (k) { return c.querySelector('[data-o="' + k + '"]'); };
  var run = function () {
    var P = v("amt"), r = v("rate") / 1200, n = Math.max(1, Math.round(v("months"))), mor = Math.min(Math.round(v("mor")), n - 1), rows = [], bal = P;
    for (var m = 1; m <= mor; m++) rows.push([m, bal * r, bal * r, 0, bal]);
    var k = n - mor, pay = r ? bal * r / (1 - Math.pow(1 + r, -k)) : bal / k;
    for (m = mor + 1; m <= n; m++) { var i = bal * r, p = Math.min(pay - i, bal); bal = Math.max(bal - p, 0); rows.push([m, i + p, i, p, bal]); }
    var total = rows.reduce(function (a, x) { return a + x[1]; }, 0);
    out("monthly").textContent = fmt(pay); out("total").textContent = fmt(total); out("interest").textContent = fmt(total - P);
    out("mornote").textContent = mor ? "First " + mor + " months: about " + fmt(P * r) + " a month (interest only)." : "";
    var csv = "Month,Payment,Interest,Principal,Balance\n" + rows.map(function (x) { return [x[0]].concat(x.slice(1).map(function (y) { return y.toFixed(2); })).join(","); }).join("\n");
    out("csv").href = "data:text/csv;charset=utf-8," + encodeURIComponent(csv);
  };
  c.addEventListener("input", run); run();
})();
