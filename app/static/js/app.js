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
    var out = document.querySelector("[data-estimate-out]");
    var rate = parseFloat(amt.dataset.rate || "9"), mor = parseInt(amt.dataset.moratorium || "0", 10);
    var calc = function () {
      var p = parseFloat((amt.value || "0").replace(/,/g, "")), n = parseInt(tenor.value || "60", 10) - mor, r = rate / 1200;
      if (!(p > 0) || !(n > 0)) { out.textContent = "—"; return; }
      var pay = r ? p * r / (1 - Math.pow(1 + r, -n)) : p / n;
      out.textContent = "J$" + Math.round(pay).toLocaleString() + " a month" + (mor ? " after " + mor + " months of interest only" : "");
    };
    amt.addEventListener("input", calc); tenor.addEventListener("input", calc); calc();
  }
});
