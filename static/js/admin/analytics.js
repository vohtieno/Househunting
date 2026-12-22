/* ============================================================
   Analytics — Chart.js initialisers
   ============================================================ */

(function () {
  "use strict";

  if (typeof Chart === "undefined") return;

  Chart.defaults.font.family =
    'system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif';
  Chart.defaults.font.size = 11;
  Chart.defaults.color = "#64748b";

  var PALETTE = {
    slate: "#0f172a",
    slateLight: "#94a3b8",
    emerald: "#059669",
    amber: "#d97706",
    red: "#dc2626",
    blue: "#2563eb",
  };

  function readJSON(id, fallback) {
    var el = document.getElementById(id);
    if (!el) return fallback;
    try {
      return JSON.parse(el.textContent);
    } catch (e) {
      return fallback;
    }
  }

  var trendLabels = readJSON("chart-trend-labels", []);
  var trendValues = readJSON("chart-trend-values", []);
  var statusData = readJSON("chart-status", {});
  var rolesData = readJSON("chart-roles", {});
  var topLocations = readJSON("chart-top-locations", []);
  var topOwners = readJSON("chart-top-owners", []);

  /* ---------- 1. Revenue trend (line) ---------- */
  var trendCanvas = document.getElementById("revenueTrendChart");
  if (trendCanvas) {
    new Chart(trendCanvas, {
      type: "line",
      data: {
        labels: trendLabels,
        datasets: [{
          label: "Revenue (KES)",
          data: trendValues,
          borderColor: PALETTE.emerald,
          backgroundColor: "rgba(5, 150, 105, 0.08)",
          fill: true,
          tension: 0.35,
          pointRadius: 3,
          pointBackgroundColor: PALETTE.emerald,
          borderWidth: 2,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: function (ctx) {
                return "KES " + Number(ctx.parsed.y).toLocaleString();
              },
            },
          },
        },
        scales: {
          y: {
            beginAtZero: true,
            ticks: {
              callback: function (v) {
                return Number(v).toLocaleString();
              },
            },
            grid: { color: "#e2e8f0" },
          },
          x: { grid: { display: false } },
        },
      },
    });
  }

  /* ---------- 2. Listings by status (doughnut) ---------- */
  var statusCanvas = document.getElementById("listingsStatusChart");
  if (statusCanvas) {
    var statusLabels = Object.keys(statusData);
    var statusValues = statusLabels.map(function (k) {
      return statusData[k];
    });
    var statusColors = {
      Approved: PALETTE.emerald,
      Pending: PALETTE.amber,
      Rejected: PALETTE.red,
      Flagged: PALETTE.slateLight,
    };

    new Chart(statusCanvas, {
      type: "doughnut",
      data: {
        labels: statusLabels,
        datasets: [{
          data: statusValues,
          backgroundColor: statusLabels.map(function (l) {
            return statusColors[l] || PALETTE.slateLight;
          }),
          borderWidth: 0,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "62%",
        plugins: {
          legend: {
            position: "bottom",
            labels: { boxWidth: 10, boxHeight: 10, padding: 12 },
          },
        },
      },
    });
  }

  /* ---------- 3. Users by role (doughnut) ---------- */
  var roleCanvas = document.getElementById("usersRoleChart");
  if (roleCanvas) {
    var roleLabels = Object.keys(rolesData);
    var roleValues = roleLabels.map(function (k) {
      return rolesData[k];
    });
    var roleColors = {
      Owners: PALETTE.slate,
      Customers: PALETTE.blue,
      Admins: PALETTE.slateLight,
    };

    new Chart(roleCanvas, {
      type: "doughnut",
      data: {
        labels: roleLabels,
        datasets: [{
          data: roleValues,
          backgroundColor: roleLabels.map(function (l) {
            return roleColors[l] || PALETTE.slateLight;
          }),
          borderWidth: 0,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "62%",
        plugins: {
          legend: {
            position: "bottom",
            labels: { boxWidth: 10, boxHeight: 10, padding: 12 },
          },
        },
      },
    });
  }

  /* ---------- 4. Top locations (horizontal bar) ---------- */
  var locCanvas = document.getElementById("topLocationsChart");
  if (locCanvas) {
    var locLabels = topLocations.map(function (r) {
      return (r.town_area || "") + ", " + (r.county || "");
    });
    var locValues = topLocations.map(function (r) {
      return r.count;
    });

    new Chart(locCanvas, {
      type: "bar",
      data: {
        labels: locLabels,
        datasets: [{
          label: "Properties",
          data: locValues,
          backgroundColor: PALETTE.slate,
          borderRadius: 4,
          barThickness: 18,
        }],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: {
            beginAtZero: true,
            ticks: { precision: 0 },
            grid: { color: "#e2e8f0" },
          },
          y: { grid: { display: false } },
        },
      },
    });
  }

  /* ---------- 5. Top owners (horizontal bar) ---------- */
  var ownerCanvas = document.getElementById("topOwnersChart");
  if (ownerCanvas) {
    var ownerLabels = topOwners.map(function (o) {
      return o.username;
    });
    var ownerValues = topOwners.map(function (o) {
      return o.property_count;
    });

    new Chart(ownerCanvas, {
      type: "bar",
      data: {
        labels: ownerLabels,
        datasets: [{
          label: "Properties",
          data: ownerValues,
          backgroundColor: PALETTE.emerald,
          borderRadius: 4,
          barThickness: 18,
        }],
      },
      options: {
        indexAxis: "y",
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: {
            beginAtZero: true,
            ticks: { precision: 0 },
            grid: { color: "#e2e8f0" },
          },
          y: { grid: { display: false } },
        },
      },
    });
  }
})();