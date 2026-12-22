/* ============================================================
   Househunting — Administration JS
   ============================================================ */

(function () {
  "use strict";

  /* ---------- Confirm before destructive actions ---------- */

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      var message = form.getAttribute("data-confirm") || "Are you sure?";
      if (!window.confirm(message)) {
        event.preventDefault();
      }
    });
  });

  /* ---------- Auto-dismiss messages after 6s ---------- */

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

  /* ---------- Mobile sidebar toggle ---------- */

  var toggle = document.getElementById("admin-sidebar-toggle");
  var sidebar = document.getElementById("admin-sidebar");
  var backdrop = document.getElementById("admin-sidebar-backdrop");

  function setOpen(open) {
    if (!sidebar) return;
    sidebar.classList.toggle("is-open", open);
    if (backdrop) backdrop.classList.toggle("is-visible", open);
  }

  if (toggle) {
    toggle.addEventListener("click", function () {
      setOpen(!sidebar.classList.contains("is-open"));
    });
  }

  if (backdrop) {
    backdrop.addEventListener("click", function () {
      setOpen(false);
    });
  }

  /* Close mobile sidebar when clicking a nav link */
  if (sidebar) {
    sidebar.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        setOpen(false);
      });
    });
  }
})();