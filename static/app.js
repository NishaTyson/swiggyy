(() => {
  const THEME_KEY = "color-scheme";
  const SESSION_KEY = "campus_break_student";

  const metaScheme = document.querySelector('meta[name="color-scheme"]');
  const themeToggleBtn = document.getElementById("theme-toggle");
  const darkMediaQuery = window.matchMedia("(prefers-color-scheme: dark)");

  function getSystemScheme() {
    return darkMediaQuery.matches ? "dark" : "light";
  }

  function getRenderedScheme() {
    try {
      const stored = localStorage.getItem(THEME_KEY);
      if (stored === "light" || stored === "dark") return stored;
    } catch (e) {}
    return getSystemScheme();
  }

  function applyMetaScheme(storedValue) {
    metaScheme.content =
      storedValue === "light" || storedValue === "dark" ? storedValue : "light dark";
  }

  themeToggleBtn.addEventListener("click", () => {
    const target = getRenderedScheme() === "dark" ? "light" : "dark";
    const system = getSystemScheme();
    try {
      if (target === system) {
        localStorage.removeItem(THEME_KEY);
        applyMetaScheme(null);
      } else {
        localStorage.setItem(THEME_KEY, target);
        applyMetaScheme(target);
      }
    } catch (e) {
      applyMetaScheme(target);
    }
  });

  window.addEventListener("storage", (event) => {
    if (event.key === THEME_KEY) {
      applyMetaScheme(event.newValue);
    }
  });

  // App state
  const state = {
    meta: null,
    currentUser: null,
    colleges: [],
    restaurants: [],
    menu: [],
    orders: [],
    timetable: [],
    importedItems: [],
    selectedFoodId: null,
    selectedBreakKey: null,
    loaded: {
      colleges: false,
      menu: false,
      orders: false,
      timetable: false,
    },
  };

  function showToast(message, isError = false) {
    const container = document.getElementById("toast-container");
    const toast = document.createElement("div");
    toast.className = `toast ${isError ? "toast-err" : "toast-ok"}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 3800);
  }

  async function api(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const data = await res.json();
    if (!res.ok || data.ok === false) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  // ---------------- 3-Page Footer Router ----------------
  const VALID_PAGES = new Set(["order", "timetable", "orders"]);
  const pageViews = Array.from(document.querySelectorAll(".page-view"));
  const pageLinks = Array.from(document.querySelectorAll("[data-page-link]"));

  function getPageFromHash() {
    const raw = window.location.hash.replace(/^#/, "").trim();
    return VALID_PAGES.has(raw) ? raw : "order";
  }

  function applyActivePage(pageId) {
    pageViews.forEach((view) => {
      view.hidden = view.dataset.pageId !== pageId;
    });
    pageLinks.forEach((link) => {
      const active = link.dataset.pageLink === pageId;
      link.classList.toggle("is-active", active);
      if (active) {
        link.setAttribute("aria-current", "page");
      } else {
        link.removeAttribute("aria-current");
      }
    });
  }

  function navigateToPage(pageId, { updateHash = true, focusHeading = true } = {}) {
    if (!VALID_PAGES.has(pageId)) pageId = "order";
    if (updateHash && window.location.hash !== `#${pageId}`) {
      window.location.hash = `#${pageId}`;
    }

    const focusTarget = () => {
      if (focusHeading) {
        document.getElementById(`win-${pageId}-title`)?.focus();
      }
    };

    if (state.currentUser) {
      ensurePageData(pageId).catch((err) => showToast(err.message, true));
    }

    if (!document.startViewTransition) {
      applyActivePage(pageId);
      focusTarget();
      return;
    }

    const transition = document.startViewTransition(() => {
      applyActivePage(pageId);
    });
    transition.finished.finally(focusTarget);
  }

  function initPageRouter() {
    pageLinks.forEach((link) => {
      link.addEventListener("click", (e) => {
        e.preventDefault();
        navigateToPage(link.dataset.pageLink);
      });
    });

    window.addEventListener("hashchange", () => {
      navigateToPage(getPageFromHash(), { updateHash: false });
    });

    applyActivePage(getPageFromHash());
  }

  // ---------------- Auth & Session ----------------
  function saveSession(student) {
    state.currentUser = student;
    try {
      if (student) {
        localStorage.setItem(SESSION_KEY, JSON.stringify(student));
      } else {
        localStorage.removeItem(SESSION_KEY);
      }
    } catch (e) {}
  }

  function loadSession() {
    try {
      const raw = localStorage.getItem(SESSION_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && parsed.Stu_ID) {
          state.currentUser = parsed;
        }
      }
    } catch (e) {}
  }

  function updateAuthUI() {
    const authView = document.getElementById("auth-view");
    const dashView = document.getElementById("dashboard-view");
    const userPill = document.getElementById("user-pill");
    const userPillName = document.getElementById("user-pill-name");

    if (state.currentUser) {
      authView.hidden = true;
      dashView.hidden = false;
      userPill.hidden = false;
      userPillName.textContent = `${state.currentUser.Name} • ${state.currentUser.College_Name}`;
      applyActivePage(getPageFromHash());
    } else {
      authView.hidden = false;
      dashView.hidden = true;
      userPill.hidden = true;
    }
  }

  document.querySelectorAll(".auth-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      const mode = tab.dataset.authMode;
      document.querySelectorAll(".auth-tab").forEach((b) => {
        const active = b === tab;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", String(active));
      });
      document.getElementById("login-form").hidden = mode !== "login";
      document.getElementById("register-form").hidden = mode !== "register";
      if (mode === "register" && !state.loaded.colleges) {
        ensureCollegesLoaded().catch((err) => showToast(err.message, true));
      }
    });
  });

  // ---------------- Rendering ----------------
  function timeToMins(hhmm) {
    const [h, m] = String(hhmm).split(":").map(Number);
    return h * 60 + m;
  }

  function getSlotWindowMinutes(slotId) {
    if (slotId === 1) return [10 * 60 + 30, 10 * 60 + 50];
    if (slotId === 2) return [13 * 60, 13 * 60 + 30];
    if (slotId === 3) return [16 * 60 + 30, 16 * 60 + 50];
    return null;
  }

  function getTodayName() {
    const names = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
    const name = names[new Date().getDay()];
    return state.meta?.days_of_week?.includes(name) ? name : "Monday";
  }

  function matchBreakToSlotId(startMins, endMins) {
    const mid = (startMins + endMins) / 2;
    const targets = [
      { id: 1, center: 10 * 60 + 40 },
      { id: 2, center: 13 * 60 + 15 },
      { id: 3, center: 16 * 60 + 40 },
    ];
    let best = targets[0];
    let bestDist = Math.abs(mid - best.center);
    for (const t of targets.slice(1)) {
      const d = Math.abs(mid - t.center);
      if (d < bestDist) {
        best = t;
        bestDist = d;
      }
    }
    return best.id;
  }

  function isBreakEntry(entry) {
    return (
      entry.Entry_Type === "Free Slot" ||
      /\b(lunch|break|recess|free|interval|tiffin|snack|tea|meal)\b/i.test(entry.Subject_Name || "")
    );
  }

  function getDayBreaksFromTimetable(dayName) {
    const dayEntries = state.timetable.filter((e) => e.Day_Of_Week === dayName);
    const explicit = dayEntries
      .filter(isBreakEntry)
      .map((e) => ({
        key: `exp-${e.Entry_ID}`,
        title: e.Subject_Name,
        start: e.Start_Time,
        end: e.End_Time,
        slotId: matchBreakToSlotId(timeToMins(e.Start_Time), timeToMins(e.End_Time)),
        badge: "Timetable Break",
      }));

    const classes = dayEntries
      .filter((e) => !isBreakEntry(e))
      .sort((a, b) => timeToMins(a.Start_Time) - timeToMins(b.Start_Time));

    const explicitRanges = new Set(explicit.map((b) => `${b.start}-${b.end}`));
    const gaps = [];
    for (let i = 0; i < classes.length - 1; i++) {
      const endM = timeToMins(classes[i].End_Time);
      const nextM = timeToMins(classes[i + 1].Start_Time);
      const diff = nextM - endM;
      if (diff >= 10 && diff <= 120) {
        const s = classes[i].End_Time;
        const e = classes[i + 1].Start_Time;
        if (!explicitRanges.has(`${s}-${e}`)) {
          gaps.push({
            key: `gap-${dayName}-${s}-${e}`,
            title: `Free Gap (${diff} min)`,
            start: s,
            end: e,
            slotId: matchBreakToSlotId(endM, nextM),
            badge: "Auto Break",
          });
        }
      }
    }

    return [...explicit, ...gaps].sort((a, b) => timeToMins(a.start) - timeToMins(b.start));
  }

  function isSlotFreeOnDay(slotId, dayName) {
    const win = getSlotWindowMinutes(slotId);
    if (!win) return true;
    const [sStart, sEnd] = win;
    const classes = state.timetable.filter(
      (e) => e.Day_Of_Week === dayName && e.Entry_Type !== "Free Slot"
    );
    return !classes.some((c) => {
      const cStart = timeToMins(c.Start_Time);
      const cEnd = timeToMins(c.End_Time);
      return cStart < sEnd && cEnd > sStart;
    });
  }

  function renderSlots() {
    const grid = document.getElementById("slots-grid");
    const slotSelect = document.getElementById("order-slot");
    const zoneSelect = document.getElementById("order-zone");
    const daySelect = document.getElementById("booking-day-select");
    const subEl = document.getElementById("booking-breaks-sub");

    if (!daySelect.options.length && state.meta.days_of_week) {
      state.meta.days_of_week.forEach((d) => {
        const opt = document.createElement("option");
        opt.value = d;
        opt.textContent = d;
        daySelect.appendChild(opt);
      });
      daySelect.value = getTodayName();
    }

    const selectedDay = daySelect.value || getTodayName();
    const prevSlot = slotSelect.value;
    const prevZone = zoneSelect.value;
    grid.innerHTML = "";
    slotSelect.innerHTML = "";
    zoneSelect.innerHTML = "";

    const dayBreaks = getDayBreaksFromTimetable(selectedDay);
    const slotById = new Map(state.meta.slots.map((s) => [s.slot_id, s]));

    if (dayBreaks.length) {
      dayBreaks.forEach((brk) => {
        const opt = document.createElement("option");
        opt.value = brk.key;
        opt.dataset.slotId = String(brk.slotId);
        opt.textContent = `${brk.start} – ${brk.end} • ${brk.title}`;
        slotSelect.appendChild(opt);
      });

      subEl.textContent = `${dayBreaks.length} break timing(s) fetched from your ${selectedDay} timetable. Click one to select it for booking.`;
      if (!state.selectedBreakKey || !dayBreaks.some((b) => b.key === state.selectedBreakKey)) {
        state.selectedBreakKey = dayBreaks[0].key;
      }
      slotSelect.value = state.selectedBreakKey;

      dayBreaks.forEach((brk) => {
        const matchedSlot = slotById.get(brk.slotId);
        const card = document.createElement("button");
        card.type = "button";
        card.className = `slot-card slot-free${state.selectedBreakKey === brk.key ? " is-selected" : ""}`;

        const head = document.createElement("div");
        head.className = "slot-card-head";

        const title = document.createElement("span");
        title.className = "slot-title";
        title.textContent = `${brk.start} – ${brk.end}`;

        const badge = document.createElement("span");
        badge.className = "slot-cutoff";
        badge.textContent = brk.badge;

        const win = document.createElement("span");
        win.className = "slot-window";
        win.textContent = `${brk.title}${matchedSlot ? ` • ${matchedSlot.label} (${matchedSlot.window})` : ""}`;

        card.addEventListener("click", () => {
          state.selectedBreakKey = brk.key;
          slotSelect.value = brk.key;
          renderSlots();
        });

        head.append(title, badge);
        card.append(head, win);
        grid.appendChild(card);
      });
    } else {
      state.selectedBreakKey = null;
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "No breaks yet — upload or update timetable";
      slotSelect.appendChild(opt);

      subEl.textContent = `No breaks populated for ${selectedDay} yet. Upload or update your timetable to populate break timings.`;
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "Breaks are blank until you upload or update your timetable.";
      grid.appendChild(empty);
    }

    state.meta.drop_zones.forEach((zone) => {
      const opt = document.createElement("option");
      opt.value = zone;
      opt.textContent = zone;
      zoneSelect.appendChild(opt);
    });
    if (prevZone) zoneSelect.value = prevZone;

    document.getElementById("runner-fee-display").textContent =
      Number(state.meta.runner_fee).toFixed(2);
  }

  function renderCollegesDropdown() {
    const sel = document.getElementById("reg-college");
    const prev = sel.value;
    sel.innerHTML = '<option value="">Select college...</option>';
    state.colleges.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.College_Name;
      opt.textContent = `${c.College_Name} (${c.City})`;
      sel.appendChild(opt);
    });
    if (prev) sel.value = prev;
  }

  function renderRestaurants() {
    const filterSel = document.getElementById("restaurant-filter");
    const prevFilter = filterSel.value;
    filterSel.innerHTML = '<option value="">All Restaurants</option>';

    state.restaurants.forEach((r) => {
      const opt = document.createElement("option");
      opt.value = r.Restaurant_ID;
      opt.textContent = `${r.Restaurant_Name} (${r.City})`;
      filterSel.appendChild(opt);
    });

    filterSel.value = prevFilter;
  }

  function renderMenu() {
    const grid = document.getElementById("menu-grid");
    const foodSel = document.getElementById("order-food");
    const searchVal = document.getElementById("menu-search").value.trim().toLowerCase();
    const restFilter = document.getElementById("restaurant-filter").value;

    const prevFood = foodSel.value;
    foodSel.innerHTML = '<option value="">Select food item...</option>';
    state.menu.forEach((item) => {
      const opt = document.createElement("option");
      opt.value = item.Food_ID;
      opt.textContent = `${item.Food_Name} — Rs.${Number(item.Price).toFixed(2)} (${item.Restaurant_Name})`;
      foodSel.appendChild(opt);
    });
    if (prevFood) foodSel.value = prevFood;

    const filtered = state.menu.filter((item) => {
      const matchRest = !restFilter || String(item.Restaurant_ID) === restFilter;
      const matchText =
        !searchVal ||
        item.Food_Name.toLowerCase().includes(searchVal) ||
        item.Category.toLowerCase().includes(searchVal) ||
        item.Restaurant_Name.toLowerCase().includes(searchVal);
      return matchRest && matchText;
    });

    grid.innerHTML = "";
    if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No menu items match your filter.";
      grid.appendChild(empty);
      return;
    }

    filtered.forEach((item) => {
      const card = document.createElement("article");
      card.className = `menu-card${
        String(state.selectedFoodId) === String(item.Food_ID) ? " selected" : ""
      }`;

      const top = document.createElement("div");
      const cat = document.createElement("span");
      cat.className = "menu-cat";
      cat.textContent = item.Category;

      const name = document.createElement("h4");
      name.className = "menu-name";
      name.textContent = item.Food_Name;

      const rest = document.createElement("p");
      rest.className = "menu-rest";
      rest.textContent = `${item.Restaurant_Name} • ${item.City}`;
      top.append(cat, name, rest);

      const footer = document.createElement("div");
      footer.className = "menu-footer";

      const price = document.createElement("span");
      price.className = "menu-price";
      price.textContent = `₹${Number(item.Price).toFixed(2)}`;

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-sm btn-secondary";
      btn.textContent = "Select";
      btn.addEventListener("click", () => {
        state.selectedFoodId = item.Food_ID;
        foodSel.value = String(item.Food_ID);
        renderMenu();
      });

      footer.append(price, btn);
      card.append(top, footer);
      grid.appendChild(card);
    });
  }

  function renderTimetable() {
    const list = document.getElementById("timetable-list");
    const adviceEl = document.getElementById("timetable-slot-advice");
    list.innerHTML = "";

    if (!state.timetable.length) {
      adviceEl.hidden = true;
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No classes or free slots added yet. Add your schedule on the left.";
      list.appendChild(empty);
      return;
    }

    const today = getTodayName();
    const freeSlots = (state.meta?.slots || [])
      .filter((s) => isSlotFreeOnDay(s.slot_id, today))
      .map((s) => s.label);

    if (freeSlots.length) {
      adviceEl.hidden = false;
      adviceEl.textContent = `Free break slots for ${today}: ${freeSlots.join(", ")}`;
    } else {
      adviceEl.hidden = true;
    }

    const byDay = new Map();
    state.timetable.forEach((entry) => {
      if (!byDay.has(entry.Day_Of_Week)) byDay.set(entry.Day_Of_Week, []);
      byDay.get(entry.Day_Of_Week).push(entry);
    });

    byDay.forEach((entries, day) => {
      const dayCard = document.createElement("div");
      dayCard.className = "tt-day-card";

      const title = document.createElement("h4");
      title.className = "tt-day-title";
      title.textContent = day;
      dayCard.appendChild(title);

      const entriesWrap = document.createElement("div");
      entriesWrap.className = "tt-entries";

      entries.forEach((entry) => {
        const row = document.createElement("div");
        row.className = "tt-entry";

        const main = document.createElement("div");
        main.className = "tt-entry-main";

        const subj = document.createElement("div");
        subj.className = "tt-entry-subject";
        subj.textContent = entry.Subject_Name;

        const badge = document.createElement("span");
        badge.className = "tt-type-badge";
        badge.textContent = entry.Entry_Type;
        subj.appendChild(badge);

        const meta = document.createElement("div");
        meta.className = "tt-entry-meta";
        meta.textContent = `${entry.Start_Time} – ${entry.End_Time}${
          entry.Location ? ` • ${entry.Location}` : ""
        }`;

        main.append(subj, meta);

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn btn-sm btn-danger";
        delBtn.textContent = "Remove";
        delBtn.addEventListener("click", async () => {
          try {
            const res = await api(`/api/timetable?entry_id=${entry.Entry_ID}`, {
              method: "DELETE",
            });
            showToast(res.message);
            await refreshTimetable();
          } catch (err) {
            showToast(err.message, true);
          }
        });

        row.append(main, delBtn);
        entriesWrap.appendChild(row);
      });

      dayCard.appendChild(entriesWrap);
      list.appendChild(dayCard);
    });
  }

  function getStatusPillClass(status) {
    if (status === "Delivered") return "status-pill status-ok";
    if (status === "Cancelled") return "status-pill status-err";
    if (status === "Preparing" || status === "Picked Up") return "status-pill status-warn";
    return "status-pill";
  }

  function renderOrders() {
    const tbody = document.getElementById("orders-tbody");
    tbody.innerHTML = "";

    if (!state.orders.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 7;
      td.className = "empty-cell";
      td.textContent = "No orders booked yet.";
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }

    state.orders.forEach((o) => {
      const tr = document.createElement("tr");

      const tdId = document.createElement("td");
      tdId.textContent = `#${o.Order_ID}`;

      const tdItem = document.createElement("td");
      tdItem.textContent = `${o.Food_Name} — ${o.Restaurant_Name}`;

      const tdQty = document.createElement("td");
      tdQty.textContent = o.Quantity;

      const tdSlot = document.createElement("td");
      tdSlot.textContent = `${o.Slot_Label} @ ${o.Drop_Zone}`;

      const tdTotal = document.createElement("td");
      tdTotal.textContent = `₹${Number(o.Total_Payable).toFixed(2)}`;

      const tdStatus = document.createElement("td");
      const pill = document.createElement("span");
      pill.className = getStatusPillClass(o.Status);
      pill.textContent = o.Status;
      tdStatus.appendChild(pill);

      const tdAction = document.createElement("td");
      if (o.Status === "Placed") {
        const cancelBtn = document.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.className = "btn btn-sm btn-danger";
        cancelBtn.textContent = "Cancel";
        cancelBtn.addEventListener("click", async () => {
          try {
            const res = await api("/api/orders/cancel", {
              method: "POST",
              body: JSON.stringify({ order_id: o.Order_ID }),
            });
            showToast(res.message);
            await refreshOrders();
          } catch (err) {
            showToast(err.message, true);
          }
        });
        tdAction.appendChild(cancelBtn);
      } else {
        tdAction.textContent = "—";
      }

      tr.append(tdId, tdItem, tdQty, tdSlot, tdTotal, tdStatus, tdAction);
      tbody.appendChild(tr);
    });
  }

  function renderOrderSummary(data) {
    const box = document.getElementById("order-summary");
    box.hidden = false;
    box.innerHTML = "";

    const rows = [
      ["Student", data.student],
      ["Item", `${data.item} x${data.quantity}`],
      ["Restaurant", data.restaurant],
      ["Slot", `${data.slot} (${data.delivery_window})`],
      ["Drop Zone", data.drop_zone],
      ["Food Total", `₹${Number(data.food_total).toFixed(2)}`],
      ["Runner Fee", `₹${Number(data.runner_earning).toFixed(2)}`],
    ];

    rows.forEach(([label, val]) => {
      const row = document.createElement("div");
      row.className = "summary-row";
      const l = document.createElement("span");
      l.textContent = label;
      const v = document.createElement("strong");
      v.textContent = val;
      row.append(l, v);
      box.appendChild(row);
    });

    const totalRow = document.createElement("div");
    totalRow.className = "summary-row summary-total";
    const tl = document.createElement("span");
    tl.textContent = data.Order_ID ? `Order #${data.Order_ID} Booked` : "Total Payable";
    const tv = document.createElement("span");
    tv.textContent = `₹${Number(data.total_payable).toFixed(2)}`;
    totalRow.append(tl, tv);
    box.appendChild(totalRow);

    const note = document.createElement("p");
    note.className = "summary-note";
    note.textContent = data.note;
    box.appendChild(note);
  }

  // ---------------- Data Loading ----------------
  async function ensureCollegesLoaded() {
    if (state.loaded.colleges) return;
    const colRes = await api("/api/colleges");
    state.colleges = colRes.colleges;
    state.loaded.colleges = true;
    renderCollegesDropdown();
  }

  async function ensureMenuLoaded() {
    if (state.loaded.menu) return;
    const [restRes, menuRes] = await Promise.all([
      api("/api/restaurants"),
      api("/api/menu"),
    ]);
    state.restaurants = restRes.restaurants;
    state.menu = menuRes.menu;
    state.loaded.menu = true;
    renderRestaurants();
    renderMenu();
  }

  async function refreshOrders() {
    if (!state.currentUser) return;
    const res = await api(`/api/orders?stu_id=${state.currentUser.Stu_ID}`);
    state.orders = res.orders;
    state.loaded.orders = true;
    renderOrders();
  }

  async function refreshTimetable() {
    if (!state.currentUser) return;
    const res = await api(`/api/timetable?stu_id=${state.currentUser.Stu_ID}`);
    state.timetable = res.timetable;
    state.loaded.timetable = true;
    renderTimetable();
    if (state.meta) renderSlots();
  }

  async function ensurePageData(pageId) {
    if (!state.currentUser || !state.meta?.db_connected) return;
    if (pageId === "order") {
      await ensureMenuLoaded();
      renderSlots();
    } else if (pageId === "orders" && !state.loaded.orders) {
      await refreshOrders();
    } else if (pageId === "timetable" && !state.loaded.timetable) {
      await refreshTimetable();
    }
  }

  async function loadStudentWorkspace() {
    if (!state.currentUser) return;
    state.timetable = [];
    state.selectedBreakKey = null;
    state.loaded.orders = false;
    state.loaded.timetable = true;

    const activePage = getPageFromHash();
    const tasks = [
      api("/api/timetable/clear", {
        method: "POST",
        body: JSON.stringify({ stu_id: state.currentUser.Stu_ID }),
      }),
    ];

    if (activePage === "order") {
      tasks.push(ensureMenuLoaded());
    } else if (activePage === "orders") {
      tasks.push(refreshOrders());
    }

    await Promise.all(tasks);
    renderSlots();
    renderTimetable();
    if (activePage === "orders") renderOrders();
  }

  async function initApp() {
    const dbStatusEl = document.getElementById("db-status");
    const dbAlertEl = document.getElementById("db-alert");
    const dbAlertMsg = document.getElementById("db-alert-msg");

    loadSession();
    initPageRouter();
    updateAuthUI();

    try {
      state.meta = await api("/api/meta");

      if (!state.meta.db_connected) {
        dbStatusEl.textContent = "DB Offline";
        dbStatusEl.className = "status-pill status-err";
        dbAlertEl.hidden = false;
        dbAlertMsg.textContent = state.meta.db_error || "Database connection failed.";
        return;
      }

      dbStatusEl.textContent = "MySQL Connected";
      dbStatusEl.className = "status-pill status-ok";
      dbAlertEl.hidden = true;

      if (state.currentUser) {
        await loadStudentWorkspace();
      } else {
        await ensureCollegesLoaded();
      }
    } catch (err) {
      dbStatusEl.textContent = "Server Error";
      dbStatusEl.className = "status-pill status-err";
      showToast(err.message, true);
    }
  }

  // ---------------- Event Listeners ----------------
  document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/login", {
        method: "POST",
        body: JSON.stringify({
          email: document.getElementById("login-identifier").value,
          password: document.getElementById("login-pass").value,
        }),
      });
      e.target.reset();
      saveSession(res.student);
      updateAuthUI();
      showToast(res.message);
      await loadStudentWorkspace();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/students", {
        method: "POST",
        body: JSON.stringify({
          name: document.getElementById("reg-name").value,
          email: document.getElementById("reg-email").value,
          mob_no: document.getElementById("reg-mob").value,
          college_name: document.getElementById("reg-college").value,
          password: document.getElementById("reg-pass").value,
        }),
      });
      e.target.reset();
      saveSession(res.student);
      updateAuthUI();
      showToast(res.message);
      await loadStudentWorkspace();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("btn-logout").addEventListener("click", () => {
    saveSession(null);
    state.orders = [];
    state.timetable = [];
    document.getElementById("order-summary").hidden = true;
    updateAuthUI();
    showToast("Signed out.");
  });

  document.getElementById("booking-day-select").addEventListener("change", () => {
    state.selectedBreakKey = null;
    if (state.meta) renderSlots();
  });

  document.getElementById("order-slot").addEventListener("change", (e) => {
    state.selectedBreakKey = e.target.value;
    if (state.meta) renderSlots();
  });

  document.getElementById("menu-search").addEventListener("input", renderMenu);
  document.getElementById("restaurant-filter").addEventListener("change", renderMenu);
  document.getElementById("btn-refresh-orders").addEventListener("click", () => {
    refreshOrders().catch((err) => showToast(err.message, true));
  });

  function getOrderPayload() {
    const slotSel = document.getElementById("order-slot");
    const selectedOpt = slotSel.options[slotSel.selectedIndex];
    const resolvedSlotId = Number(selectedOpt?.dataset?.slotId || slotSel.value);
    return {
      stu_id: Number(state.currentUser?.Stu_ID || 0),
      food_id: Number(document.getElementById("order-food").value),
      quantity: Number(document.getElementById("order-qty").value),
      slot_id: resolvedSlotId,
      drop_zone: document.getElementById("order-zone").value,
      test_time: document.getElementById("order-test-time").value || null,
    };
  }

  document.getElementById("btn-preview-order").addEventListener("click", async () => {
    try {
      const payload = getOrderPayload();
      const res = await api("/api/orders/preview", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      renderOrderSummary(res);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("order-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const payload = getOrderPayload();
      const res = await api("/api/orders", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      renderOrderSummary(res);
      showToast(res.message);
      await refreshOrders();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  // ---------------- Timetable Photo / PDF Import ----------------
  function renderImportPreview(data) {
    const previewBox = document.getElementById("tt-import-preview");
    const summaryEl = document.getElementById("tt-import-summary");
    const itemsEl = document.getElementById("tt-import-items");

    const combined = [
      ...(data.breaks || []).map((b) => ({ ...b, isBreak: true })),
      ...(data.entries || []).filter((e) => e.entry_type !== "Free Slot").map((e) => ({ ...e, isBreak: false })),
    ];

    state.importedItems = combined;
    itemsEl.innerHTML = "";

    if (!combined.length) {
      previewBox.hidden = true;
      showToast("No time ranges found in that file. Try a clearer photo or PDF.", true);
      return;
    }

    const slotNames = [...new Set((data.matching_slots || []).map((s) => s.label))];
    const breakCount = (data.breaks || []).length;
    const classCount = combined.length - breakCount;
    summaryEl.textContent =
      `Detected ${classCount} class(es) & ${breakCount} break timing(s)` +
      (slotNames.length ? ` • Matching delivery slots: ${slotNames.join(", ")}` : "");

    combined.forEach((item, idx) => {
      const row = document.createElement("label");
      row.className = `import-item${item.isBreak ? " import-item-break" : ""}`;

      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = true;
      cb.dataset.importIdx = String(idx);

      const text = document.createElement("span");
      text.textContent = `${item.day_of_week} • ${item.start_time}–${item.end_time} • ${item.subject_name} (${item.entry_type})`;

      row.append(cb, text);
      itemsEl.appendChild(row);
    });

    previewBox.hidden = false;
  }

  async function handleTimetableFile(file) {
    if (!file) return;
    const statusPill = document.getElementById("tt-import-status");
    statusPill.hidden = false;
    statusPill.textContent = "Scanning...";
    statusPill.className = "status-pill status-warn";

    try {
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(new Error("Could not read file."));
        reader.readAsDataURL(file);
      });

      const res = await api("/api/timetable/import", {
        method: "POST",
        body: JSON.stringify({
          filename: file.name,
          content_base64: dataUrl,
        }),
      });

      statusPill.textContent = "Scanned";
      statusPill.className = "status-pill status-ok";
      renderImportPreview(res);
    } catch (err) {
      statusPill.textContent = "Scan Failed";
      statusPill.className = "status-pill status-err";
      showToast(err.message, true);
    }
  }

  const dropzone = document.getElementById("tt-dropzone");
  const fileInput = document.getElementById("tt-file-input");

  fileInput.addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (file) handleTimetableFile(file);
    fileInput.value = "";
  });

  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("is-dragover");
  });

  dropzone.addEventListener("dragleave", () => {
    dropzone.classList.remove("is-dragover");
  });

  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("is-dragover");
    const file = e.dataTransfer?.files?.[0];
    if (file) handleTimetableFile(file);
  });

  document.getElementById("btn-load-sample-tt").addEventListener("click", async () => {
    try {
      const res = await api("/api/timetable/sample", {
        method: "POST",
        body: JSON.stringify({
          stu_id: Number(state.currentUser?.Stu_ID || 0),
        }),
      });
      showToast(res.message);
      await refreshTimetable();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById("btn-discard-import").addEventListener("click", () => {
    state.importedItems = [];
    document.getElementById("tt-import-preview").hidden = true;
    document.getElementById("tt-import-status").hidden = true;
  });

  document.getElementById("btn-save-import").addEventListener("click", async () => {
    const checked = Array.from(document.querySelectorAll("[data-import-idx]:checked"))
      .map((cb) => state.importedItems[Number(cb.dataset.importIdx)])
      .filter(Boolean);

    if (!checked.length) {
      showToast("Select at least one entry to save.", true);
      return;
    }

    try {
      const res = await api("/api/timetable/bulk", {
        method: "POST",
        body: JSON.stringify({
          stu_id: Number(state.currentUser?.Stu_ID || 0),
          entries: checked,
        }),
      });
      showToast(res.message);
      state.importedItems = [];
      document.getElementById("tt-import-preview").hidden = true;
      document.getElementById("tt-import-status").hidden = true;
      await refreshTimetable();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  initApp();
})();
