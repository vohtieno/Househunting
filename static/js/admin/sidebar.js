/* ============================================================
   Sidebar drawer + collapsible nav groups
   Desktop: hover opens groups (CSS), click toggles too.
   Mobile: tap toggles groups; drawer opens/closes.
   ============================================================ */

(function () {
  "use strict";

  var sidebar = document.getElementById("admin-sidebar");
  var backdrop = document.getElementById("admin-sidebar-backdrop");
  var openBtn = document.getElementById("admin-sidebar-open");
  var closeBtn = document.getElementById("admin-sidebar-close");
  var DESKTOP = window.matchMedia("(min-width: 1024px)");

  function setDrawer(open) {
    if (!sidebar) return;
    sidebar.classList.toggle("is-open", open);
    if (backdrop) backdrop.classList.toggle("is-visible", open);
    if (openBtn) openBtn.classList.toggle("is-hidden", open);
    document.body.classList.toggle("sidebar-open", open);
  }

  if (openBtn) openBtn.addEventListener("click", function () { setDrawer(true); });
  if (closeBtn) closeBtn.addEventListener("click", function () { setDrawer(false); });
  if (backdrop) backdrop.addEventListener("click", function () { setDrawer(false); });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") setDrawer(false);
  });

  if (sidebar) {
    sidebar.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        if (!DESKTOP.matches) setDrawer(false);
      });
    });
  }

  function onBreakpoint(e) { if (e.matches) setDrawer(false); }
  if (DESKTOP.addEventListener) DESKTOP.addEventListener("change", onBreakpoint);
  else if (DESKTOP.addListener) DESKTOP.addListener(onBreakpoint);

  /* Collapsible groups */
  document.querySelectorAll(".nav-group").forEach(function (group) {
    var toggle = group.querySelector(".nav-group__toggle");
    var hasActive = group.querySelector(".admin-sidebar__sublink.is-active");

    if (hasActive) {
      group.classList.add("has-active");
      group.classList.add("is-open");
      if (toggle) toggle.setAttribute("aria-expanded", "true");
    }

    if (!toggle) return;

    toggle.addEventListener("click", function () {
      var open = !group.classList.contains("is-open");
      group.classList.toggle("is-open", open);
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });
})();