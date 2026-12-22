/* ============================================================
   Sidebar — icon rail on small screens, expands on click.
   Desktop: hover reveals nav groups.
   ============================================================ */

(function () {
  "use strict";

  var sidebar = document.getElementById("admin-sidebar");
  var backdrop = document.getElementById("admin-sidebar-backdrop");
  var closeBtn = document.getElementById("admin-sidebar-close");
  var DESKTOP = window.matchMedia("(min-width: 1024px)");

  if (!sidebar) return;

  /* ---------- Expand / collapse the rail ---------- */

  function setOpen(open) {
    sidebar.classList.toggle("is-open", open);
    if (backdrop) backdrop.classList.toggle("is-visible", open);
    document.body.classList.toggle("sidebar-open", open && !DESKTOP.matches);
  }

  /* Clicking anywhere on the collapsed rail expands it */
  sidebar.addEventListener("click", function (event) {
    if (DESKTOP.matches) return;                     // desktop: always expanded
    if (sidebar.classList.contains("is-open")) return;
    if (event.target.closest("a, button")) return;   // don't hijack link/button clicks
    setOpen(true);
  });

  /* Group toggles: in rail mode → expand rail first; when expanded → accordion */
  sidebar.querySelectorAll(".nav-group__toggle").forEach(function (toggle) {
    toggle.addEventListener("click", function (event) {
      if (DESKTOP.matches) return;

      if (!sidebar.classList.contains("is-open")) {
        event.preventDefault();
        event.stopPropagation();
        setOpen(true);
        return;
      }

      var group = toggle.closest(".nav-group");
      var open = !group.classList.contains("is-open");
      group.classList.toggle("is-open", open);
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });

  /* Close button inside the expanded sidebar */
  if (closeBtn) {
    closeBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      setOpen(false);
    });
  }

  /* Backdrop click collapses */
  if (backdrop) {
    backdrop.addEventListener("click", function () { setOpen(false); });
  }

  /* Escape collapses */
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") setOpen(false);
  });

  /* Clicking a sublink collapses the rail on mobile after navigation */
  sidebar.querySelectorAll("a").forEach(function (link) {
    link.addEventListener("click", function () {
      if (DESKTOP.matches) return;
      setTimeout(function () { setOpen(false); }, 10);
    });
  });

  /* If viewport grows to desktop, drop the is-open state */
  function onBreakpoint(e) {
    if (e.matches) setOpen(false);
  }
  if (DESKTOP.addEventListener) DESKTOP.addEventListener("change", onBreakpoint);
  else if (DESKTOP.addListener) DESKTOP.addListener(onBreakpoint);

  /* Mark groups that contain the active sublink */
  sidebar.querySelectorAll(".nav-group").forEach(function (group) {
    if (group.querySelector(".admin-sidebar__sublink.is-active")) {
      group.classList.add("has-active");
    }
  });
})();