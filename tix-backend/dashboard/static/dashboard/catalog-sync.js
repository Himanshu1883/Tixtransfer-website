(() => {
  const root = document.getElementById("catalog-sync-config");
  if (!root) return;
  const cell = (value) => {
    const td = document.createElement("td");
    td.textContent = value;
    return td;
  };
  function render(runs) {
    const current =
      runs.find((run) =>
        ["running", "queued", "stopping"].includes(run.status),
      ) || runs[0];
    document.getElementById("catalog-progress").textContent = current
      ? `#${current.id} · ${current.status} · ${current.error || current.progress || "Waiting for the catalog worker."}`
      : "No syncs yet.";
    document.getElementById("catalog-stop-run").value = current?.id || "";
    const stopButton = document.getElementById("catalog-stop-button");
    stopButton.disabled =
      !current || !["queued", "running"].includes(current.status);
    stopButton.textContent =
      current?.status === "stopping" ? "Stopping…" : "Stop sync";
    const counts = document.getElementById("catalog-counts");
    counts.replaceChildren();
    for (const kind of [
      "categories",
      "venues",
      "performers",
      "tournaments",
      "events",
    ]) {
      const stats = current?.counts?.[kind] || {};
      const tr = document.createElement("tr");
      [kind, stats.synced || 0, stats.added || 0, stats.replaced || 0].forEach(
        (value) => tr.append(cell(value)),
      );
      const action = document.createElement("td");
      const form = document
        .getElementById("catalog-sync-form")
        .content.cloneNode(true);
      form.querySelector('[name="scope"]').value = kind;
      form
        .querySelector("button")
        .setAttribute("aria-label", `Sync ${kind} now`);
      action.append(form);
      tr.append(action);
      counts.append(tr);
    }
    const history = document.getElementById("catalog-runs");
    history.replaceChildren();
    if (!runs.length) {
      const tr = document.createElement("tr");
      const td = cell("Your sync history will appear here.");
      td.colSpan = 5;
      tr.append(td);
      history.append(tr);
    }
    for (const run of runs) {
      const tr = document.createElement("tr");
      [
        run.id,
        new Date(run.started_at || run.created_at).toLocaleString("en-IN", {
          timeZone: "Asia/Kolkata",
        }),
        `${run.trigger} · ${run.scope}`,
        run.status,
        run.error || run.progress,
      ].forEach((value) => tr.append(cell(value)));
      history.append(tr);
    }
  }
  render(
    JSON.parse(document.getElementById("catalog-initial-runs").textContent),
  );
  async function poll() {
    try {
      const response = await fetch(root.dataset.statusUrl, {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok || response.redirected)
        throw new Error("Status unavailable");
      const data = await response.json();
      render(data.runs);
      document.getElementById("catalog-worker-state").textContent =
        data.runs.some((run) => run.status === "running")
          ? "Catalog sync is running."
          : data.worker_seen_at &&
              Date.now() - Date.parse(data.worker_seen_at) < 120000
            ? "Catalog worker is available."
            : root.dataset.autostart === "true"
              ? "Ready. A local worker will start when you sync."
              : "Worker is offline. Start the catalog worker to process queued syncs.";
      document.getElementById("catalog-next-run").textContent = data.next_run_at
        ? `Next scheduled sync: ${new Date(data.next_run_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST`
        : "Automated sync is disabled.";
    } catch (_) {
      document.getElementById("catalog-worker-state").textContent =
        "Cannot refresh status. Check your connection or sign in again.";
    }
    setTimeout(poll, 2000);
  }
  poll();
})();
