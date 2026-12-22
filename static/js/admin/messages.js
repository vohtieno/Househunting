/* ============================================================
   Flash messages + confirm-before-action forms
   ============================================================ */

(function () {
  "use strict";

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      var message = form.getAttribute("data-confirm") || "Are you sure?";
      if (!window.confirm(message)) event.preventDefault();
    });
  });

  var messages = document.querySelectorAll(".message");
  if (messages.length) {
    setTimeout(function () {
      messages.forEach(function (el) {
        el.style.transition = "opacity 0.4s ease";
        el.style.opacity = "0";
        setTimeout(function () {
          if (el.parentNode) el.parentNode.removeChild(el);
        }, 400);
      });
    }, 6000);
  }
})();