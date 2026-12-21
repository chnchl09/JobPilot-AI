(() => {
  "use strict";

  const state = { token: null, user: null, jobs: [], resumes: [], mode: "login", loading: false, profile: null, aiConfigured: false, discoveryPage: 1 };
  const byId = (id) => document.getElementById(id);
  const elements = {
    landing: byId("landing-screen"), shell: byId("app-shell"),
    auth: byId("auth-overlay"), authForm: byId("auth-form"), authError: byId("auth-error"),
    authTitle: byId("auth-title"), authSubmit: byId("auth-submit"), email: byId("email-input"),
    password: byId("password-input"), loginTab: byId("login-tab"), registerTab: byId("register-tab"),
    tbody: byId("jobs-body"), empty: byId("empty-state"), noResults: byId("no-results"),
    search: byId("search-input"), status: byId("status-filter"), dialog: byId("job-dialog"),
    aiConsent: byId("ai-consent"),
    aiForm: byId("ai-form"),
    jobForm: byId("job-form"), jobError: byId("job-error"), toast: byId("toast"),
  };
  const statuses = ["saved", "applied", "interviewing", "offer", "rejected", "withdrawn"];
  let toastTimer;

  async function api(path, options = {}) {
    const headers = { Accept: "application/json", ...(options.headers || {}) };
    if (options.body !== undefined && !(options.body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
    }
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    const response = await fetch(`/api/v1${path}`, { ...options, headers, cache: "no-store" });
    if (response.status === 401 && state.token) {
      clearSession();
      showAuth("login");
      throw new Error("Your session ended. Sign in again to continue.");
    }
    if (response.status === 204) return null;
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload?.error?.message || "Something went wrong. Please try again.");
    return payload;
  }

  function showAuth(mode) {
    state.mode = mode;
    const isRegister = mode === "register";
    elements.loginTab.classList.toggle("selected", !isRegister);
    elements.registerTab.classList.toggle("selected", isRegister);
    elements.authTitle.innerHTML = isRegister ? "Start with a<br>little direction." : "Your search,<br>with direction.";
    elements.authSubmit.innerHTML = isRegister ? "Create account <span>→</span>" : "Sign in <span>→</span>";
    elements.password.autocomplete = isRegister ? "new-password" : "current-password";
    elements.authError.hidden = true;
    elements.landing.hidden = true;
    elements.shell.hidden = true;
    elements.auth.hidden = false;
    const route = mode === "register" ? "#register" : "#login";
    if (window.location.hash !== route) window.history.replaceState(null, "", route);
    window.setTimeout(() => elements.email.focus(), 0);
  }

  function showLanding() {
    elements.auth.hidden = true;
    elements.shell.hidden = true;
    elements.landing.hidden = false;
  }

  function clearSession() {
    state.token = null;
    state.user = null;
    state.jobs = [];
    state.resumes = [];
    state.profile = null;
    byId("profile-email").textContent = "Guest";
    byId("avatar").textContent = "?";
    byId("logout-button").hidden = true;
    renderJobs();
  }

  async function enterWorkspace(token, user) {
    state.token = token;
    state.user = user;
    elements.auth.hidden = true;
    byId("profile-email").textContent = user.email;
    byId("avatar").textContent = (user.email?.[0] || "J").toUpperCase();
    byId("logout-button").hidden = false;
    byId("settings-email").textContent = user.email;
    const name = user.email?.split("@")[0]?.split(/[._-]/)[0] || "there";
    byId("greeting").textContent = `Make your next move, ${name}.`;
    try { await loadJobs(); }
    catch (error) { showToast(error.message); }
    const target = "#overview";
    if (window.location.hash === target) renderView("overview");
    else window.location.hash = target;
  }

  function renderView(route) {
    elements.landing.hidden = true;
    elements.auth.hidden = true;
    elements.shell.hidden = false;
    const view = route.split("/")[0];
    const isProfile = view === "profile";
    const isSettings = view === "settings";
    const isResumes = view === "resumes";
    const isAI = view === "ai";
    const isMatching = view === "matching";
    const isDiscovery = view === "discover";
    const isApplications = view === "applications";
    byId("profile-view").hidden = !isProfile;
    byId("settings-view").hidden = !isSettings;
    byId("resume-view").hidden = !isResumes;
    byId("ai-view").hidden = !isAI;
    byId("matching-view").hidden = !isMatching;
    byId("discovery-view").hidden = !isDiscovery;
    byId("applications").hidden = isProfile || isSettings || isResumes || isAI || isMatching || isDiscovery;
    byId("stat-grid").hidden = isProfile || isSettings || isApplications || isResumes || isAI || isMatching || isDiscovery;
    byId("page-heading").hidden = isProfile || isSettings || isApplications || isResumes || isAI || isMatching || isDiscovery;
    byId("top-add").hidden = isProfile || isSettings || isResumes || isAI || isMatching || isDiscovery;
    const labels = { overview: "Overview", applications: "Applications", discover: "Discover jobs", resumes: "Resumes", ai: "AI assistance", matching: "Job matching", profile: "Candidate profile", settings: "Settings" };
    byId("breadcrumb-label").textContent = labels[view] || "Overview";
    document.querySelectorAll(".nav-link").forEach((link) => {
      link.classList.toggle("active", link.getAttribute("href") === `#${view}`);
    });
    if (isProfile) loadProfile();
    if (isResumes) loadResumes();
    if (isAI) { loadResumes(); loadAIStatus(); updateAIForm(); }
    if (isDiscovery) loadDiscoveryProviders();
    if (isApplications && route.includes("/")) openJobDetails(route.split("/").slice(1).join("/"));
  }

  function handleRoute() {
    const route = window.location.hash.replace(/^#/, "") || "home";
    if (!state.token) {
      if (route === "login" || route === "register") showAuth(route);
      else showLanding();
      return;
    }
    renderView(route);
  }

  async function loadJobs() {
    const result = await api("/jobs?limit=100&offset=0");
    state.jobs = result.items;
    renderJobs();
  }

  async function loadDiscoveryProviders() {
    const status = byId("discovery-status");
    try {
      const response = await api("/discovery/providers");
      if (!response.providers.length) {
        status.textContent = "No licensed job provider is enabled. Adzuna listings remain off until account access and product permissions are confirmed.";
        return;
      }
      status.textContent = `Connected source: ${response.providers.map((provider) => provider.name).join(", ")}. Filters are limited to fields those providers explicitly return.`;
    } catch (error) {
      status.textContent = error.message;
    }
  }

  function renderDiscoveryJobs(jobs) {
    const results = byId("discovery-results");
    results.replaceChildren();
    jobs.forEach((job) => {
      const card = document.createElement("article");
      card.className = "discovery-job-card";
      const heading = document.createElement("div");
      heading.className = "discovery-job-heading";
      const details = document.createElement("div");
      addText(details, "h3", job.title);
      addText(details, "p", `${job.company || "Company not supplied"} · ${job.location || "Location not supplied"}`);
      if (job.provider === "Adzuna") {
        const attribution = document.createElement("a");
        attribution.className = "discovery-attribution adzuna-attribution";
        attribution.href = "https://www.adzuna.in/";
        attribution.target = "_blank";
        attribution.rel = "noopener noreferrer";
        attribution.textContent = "Adzuna";
        attribution.setAttribute("aria-label", "Job listing provided by Adzuna");
        heading.append(details, attribution);
      } else {
        heading.append(details);
        addText(heading, "span", job.attribution, "discovery-attribution");
      }
      card.append(heading);
      if (job.summary) addText(card, "p", job.summary, "discovery-summary");
      const meta = [job.category, job.experience_level, job.work_mode, job.employment_type, job.salary]
        .filter(Boolean).join(" · ");
      if (meta) addText(card, "p", meta, "discovery-meta");
      const actions = document.createElement("div");
      actions.className = "discovery-actions";
      const sourceLink = document.createElement("a");
      sourceLink.href = job.url;
      sourceLink.target = "_blank";
      sourceLink.rel = "noopener noreferrer";
      sourceLink.className = "button button-light";
      sourceLink.textContent = "View source listing ↗";
      actions.append(sourceLink);
      const trackButton = document.createElement("button");
      trackButton.type = "button";
      trackButton.className = "button button-dark";
      trackButton.textContent = "Track this job";
      trackButton.disabled = !job.company;
      if (!job.company) {
        trackButton.title = "This listing cannot be tracked because the provider did not supply a company.";
      }
      trackButton.addEventListener("click", async () => {
        if (state.jobs.some((item) => item.url && item.url === job.url)) {
          showToast("This listing is already in your application tracker.");
          return;
        }
        trackButton.disabled = true;
        try {
          const result = await api("/jobs", {
            method: "POST",
            body: JSON.stringify({
              title: job.title,
              company: job.company,
              location: job.location || null,
              url: job.url,
              status: "saved",
              notes: `Source: ${job.attribution}`,
            }),
          });
          state.jobs.unshift(result.job);
          renderJobs();
          showToast("Job added to your tracker.");
        } catch (error) {
          showToast(error.message);
        } finally {
          trackButton.disabled = false;
        }
      });
      actions.append(trackButton);
      card.append(actions);
      results.append(card);
    });
    if (!jobs.length) addText(results, "p", "No listings matched this search.", "discovery-empty");
  }

  async function searchDiscovery(page = 1) {
    const params = new URLSearchParams({
      keyword: byId("discovery-keyword").value.trim(),
      location: byId("discovery-location").value.trim(),
      page: String(page),
      per_page: "20",
    });
    for (const [field, id] of [
      ["category", "discovery-category"],
      ["experience_level", "discovery-experience"],
      ["work_mode", "discovery-work-mode"],
    ]) {
      if (byId(id).value) params.set(field, byId(id).value);
    }
    const button = byId("search-discovery");
    const error = byId("discovery-error");
    error.hidden = true;
    button.disabled = true;
    byId("discovery-pagination").hidden = true;
    byId("discovery-results").replaceChildren();
    try {
      const response = await api(`/discovery/search?${params}`);
      state.discoveryPage = response.pagination.page;
      renderDiscoveryJobs(response.items);
      const pagination = byId("discovery-pagination");
      pagination.hidden = false;
      byId("discovery-page-label").textContent = `Page ${response.pagination.page}`;
      byId("discovery-previous").disabled = response.pagination.page <= 1;
      byId("discovery-next").disabled = !response.pagination.has_more;
      if (response.warnings.length) byId("discovery-status").textContent = response.warnings.join(" ");
    } catch (requestError) {
      error.textContent = requestError.message;
      error.hidden = false;
    } finally {
      button.disabled = false;
    }
  }

  function splitList(value) {
    return value.split(",").map((item) => item.trim()).filter(Boolean);
  }

  async function loadProfile() {
    try {
      const response = await api("/profile");
      state.profile = response.profile;
      const profile = response.profile;
      byId("profile-first-name").value = profile.first_name;
      byId("profile-last-name").value = profile.last_name;
      byId("profile-headline").value = profile.headline;
      byId("profile-track").value = profile.role_track;
      byId("profile-years").value = profile.years_experience;
      byId("profile-location").value = profile.location;
      byId("profile-work-mode").value = profile.work_mode;
      byId("profile-roles").value = profile.target_roles.join(", ");
      byId("profile-skills").value = profile.skills.join(", ");
      byId("profile-subjects").value = profile.teaching_subjects.join(", ");
      byId("profile-preferred-locations").value = profile.preferred_locations.join(", ");
      byId("profile-bio").value = profile.bio;
      byId("profile-saved-at").textContent = profile.updated_at ? `Last saved ${formatDate(profile.updated_at.slice(0, 10))}` : "Your profile is private to your account.";
    } catch (error) { showToast(error.message); }
  }

  async function loadResumes() {
    try {
      const response = await api("/resumes");
      state.resumes = response.items;
      renderResumes();
      updateAIForm();
    } catch (error) { showToast(error.message); }
  }

  function renderResumes() {
    const list = byId("resume-list");
    list.replaceChildren();
    byId("resume-empty").hidden = state.resumes.length !== 0;
    state.resumes.forEach((resume) => {
      const row = document.createElement("article");
      row.className = "resume-row";
      addText(row, "span", "▧", "resume-doc-icon");
      const details = document.createElement("div");
      details.className = "resume-row-details";
      addText(details, "strong", resume.filename);
      addText(details, "span", `${formatBytes(resume.file_size)} · Added ${formatDate(resume.created_at.slice(0, 10))}`);
      row.append(details);
      const stateLabel = resume.parse_status === "parsed" ? "Text ready" : "No selectable text";
      addText(row, "span", stateLabel, `resume-parse-state ${resume.parse_status}`);
      const actions = document.createElement("div");
      actions.className = "resume-row-actions";
      const preview = addText(actions, "button", "View text");
      preview.type = "button";
      preview.disabled = resume.parse_status !== "parsed";
      preview.addEventListener("click", () => previewResume(resume));
      const download = addText(actions, "button", "Download");
      download.type = "button";
      download.addEventListener("click", () => downloadResume(resume));
      const remove = addText(actions, "button", "Delete", "resume-delete");
      remove.type = "button";
      remove.addEventListener("click", () => deleteResume(resume));
      row.append(actions);
      list.append(row);
    });
    const select = byId("ai-resume");
    const currentId = select.value;
    select.replaceChildren();
    if (!state.resumes.length) {
      addText(select, "option", "Upload a resume first").value = "";
    } else {
      state.resumes.forEach((resume) => {
        const option = addText(select, "option", resume.filename);
        option.value = resume.id;
      });
      if (state.resumes.some((resume) => resume.id === currentId)) select.value = currentId;
    }
  }

  async function loadAIStatus() {
    try {
      const result = await api("/ai/status");
      state.aiConfigured = result.configured;
      byId("ai-status").textContent = result.configured
        ? `Connected · ${result.model}`
        : "Provider not configured";
      byId("ai-status").classList.toggle("configured", result.configured);
      updateAIForm();
    } catch (error) { showToast(error.message); }
  }

  function updateAIForm() {
    const task = byId("ai-task").value;
    const needsResume = task !== "job_description_analysis";
    const needsJob = task !== "resume_analysis";
    byId("ai-resume").closest(".form-field").hidden = !needsResume;
    byId("ai-job-description").closest(".form-field").hidden = !needsJob;
    byId("ai-job-description").required = needsJob;
    const hasResume = !needsResume || Boolean(byId("ai-resume").value);
    const hasDescription = !needsJob || Boolean(byId("ai-job-description").value.trim());
    byId("run-ai").disabled = !state.aiConfigured || !elements.aiConsent.checked || !hasResume || !hasDescription;
  }

  function formatBytes(bytes) {
    return bytes < 1024 * 1024 ? `${Math.ceil(bytes / 1024)} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  async function previewResume(resume) {
    try {
      const result = await api(`/resumes/${encodeURIComponent(resume.id)}/text`);
      byId("resume-preview-title").textContent = resume.filename;
      byId("resume-preview-text").textContent = result.text;
      byId("resume-preview-dialog").showModal();
    } catch (error) { showToast(error.message); }
  }

  async function downloadResume(resume) {
    try {
      const response = await fetch(`/api/v1/resumes/${encodeURIComponent(resume.id)}/file`, {
        headers: { Authorization: `Bearer ${state.token}` }, cache: "no-store",
      });
      if (response.status === 401) {
        clearSession();
        showAuth("login");
        return;
      }
      if (!response.ok) throw new Error("The resume could not be downloaded.");
      const objectUrl = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = resume.filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (error) { showToast(error.message); }
  }

  async function deleteResume(resume) {
    if (!window.confirm(`Delete ${resume.filename} from your resume library?`)) return;
    try {
      await api(`/resumes/${encodeURIComponent(resume.id)}`, { method: "DELETE" });
      state.resumes = state.resumes.filter((item) => item.id !== resume.id);
      renderResumes();
      showToast("Resume deleted.");
    } catch (error) { showToast(error.message); }
  }

  function formatDate(value) {
    if (!value) return "—";
    const date = new Date(`${value}T12:00:00`);
    return Number.isNaN(date.valueOf()) ? "—" : new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" }).format(date);
  }

  function addText(parent, tag, text, className) {
    const node = document.createElement(tag);
    node.textContent = text;
    if (className) node.className = className;
    parent.append(node);
    return node;
  }

  function jobRow(job) {
    const row = document.createElement("tr");
    const role = document.createElement("td");
    const roleWrap = document.createElement("div");
    roleWrap.className = "role-cell";
    addText(roleWrap, "span", (job.company || "?").trim().charAt(0).toUpperCase(), "company-avatar");
    const copy = document.createElement("div");
    copy.className = "role-copy";
    const title = document.createElement(job.url ? "a" : "strong");
    title.textContent = job.title;
    if (job.url) {
      title.href = job.url;
      title.target = "_blank";
      title.rel = "noopener noreferrer";
      title.className = "job-link";
    }
    copy.append(title);
    addText(copy, "span", job.company);
    roleWrap.append(copy);
    role.append(roleWrap);
    row.append(role);
    addText(row, "td", job.location || "Not specified");
    addText(row, "td", job.status, `status-pill status-${job.status}`);
    addText(row, "td", formatDate(job.applied_on || job.created_at?.slice(0, 10)), "date-cell");
    const actions = document.createElement("td");
    actions.className = "row-actions";
    const menuButton = document.createElement("button");
    menuButton.type = "button";
    menuButton.className = "row-menu";
    menuButton.textContent = "···";
    menuButton.setAttribute("aria-label", `Actions for ${job.title} at ${job.company}`);
    menuButton.setAttribute("aria-expanded", "false");
    menuButton.addEventListener("click", () => {
      document.querySelectorAll(".action-menu").forEach((menu) => menu.remove());
      const menu = document.createElement("div");
      menu.className = "action-menu";
      menuButton.setAttribute("aria-expanded", "true");
      const details = addText(menu, "button", "View details");
      details.type = "button";
      details.addEventListener("click", () => { window.location.hash = `#applications/${encodeURIComponent(job.id)}`; });
      const edit = addText(menu, "button", "Edit application");
      edit.type = "button";
      edit.addEventListener("click", () => openJobDialog(job));
      const remove = addText(menu, "button", "Delete", "delete-action");
      remove.type = "button";
      remove.addEventListener("click", () => deleteJob(job));
      actions.append(menu);
    });
    actions.append(menuButton);
    row.append(actions);
    return row;
  }

  function renderJobs() {
    const query = elements.search.value.trim().toLocaleLowerCase();
    const filterStatus = elements.status.value;
    const filtered = state.jobs.filter((job) => {
      const matchesText = !query || `${job.title} ${job.company} ${job.location || ""}`.toLocaleLowerCase().includes(query);
      return matchesText && (filterStatus === "all" || job.status === filterStatus);
    });
    elements.tbody.replaceChildren(...filtered.map(jobRow));
    const total = state.jobs.length;
    byId("stat-total").textContent = String(total);
    byId("stat-progress").textContent = String(state.jobs.filter((job) => ["applied", "interviewing"].includes(job.status)).length);
    byId("stat-interviews").textContent = String(state.jobs.filter((job) => job.status === "interviewing").length);
    byId("stat-offers").textContent = String(state.jobs.filter((job) => job.status === "offer").length);
    byId("nav-count").textContent = String(total);
    byId("heading-total").textContent = String(total);
    elements.empty.hidden = total !== 0;
    elements.noResults.hidden = total === 0 || filtered.length !== 0;
    byId("results-label").textContent = total === 0 ? "Your application history" : `Showing ${filtered.length} of ${total} application${total === 1 ? "" : "s"}`;
    byId("clear-search").hidden = !query && filterStatus === "all";
    byId("clear-search").onclick = () => { elements.search.value = ""; elements.status.value = "all"; renderJobs(); };
  }

  function openJobDialog(job = null) {
    elements.jobForm.reset();
    byId("job-id").value = job?.id || "";
    byId("dialog-title").textContent = job ? "Update application" : "Add an application";
    byId("save-job").innerHTML = job ? "Save changes <span>→</span>" : "Save application <span>→</span>";
    byId("job-title").value = job?.title || "";
    byId("job-company").value = job?.company || "";
    byId("job-location").value = job?.location || "";
    byId("job-status").value = job?.status || "saved";
    byId("job-applied-on").value = job?.applied_on || "";
    byId("job-url").value = job?.url || "";
    byId("job-notes").value = job?.notes || "";
    elements.jobError.hidden = true;
    document.querySelectorAll(".action-menu").forEach((menu) => menu.remove());
    elements.dialog.showModal();
    byId("job-title").focus();
  }

  async function openJobDetails(id) {
    if (!id) return;
    try {
      const result = await api(`/jobs/${encodeURIComponent(id)}`);
      const job = result.job;
      const content = byId("job-details-content");
      content.replaceChildren();
      const heading = document.createElement("div");
      heading.className = "detail-heading";
      addText(heading, "span", (job.company || "?").trim().charAt(0).toUpperCase(), "company-avatar detail-avatar");
      const titleBlock = document.createElement("div");
      addText(titleBlock, "h2", job.title);
      addText(titleBlock, "p", job.company);
      heading.append(titleBlock);
      content.append(heading);
      const grid = document.createElement("div");
      grid.className = "detail-grid";
      const values = [["STATUS", job.status], ["LOCATION", job.location || "Not specified"], ["DATE APPLIED", formatDate(job.applied_on)], ["CREATED", formatDate(job.created_at?.slice(0, 10))]];
      values.forEach(([label, value]) => {
        const item = document.createElement("div");
        addText(item, "span", label, "detail-label");
        addText(item, "strong", value, "detail-value");
        grid.append(item);
      });
      content.append(grid);
      const notes = document.createElement("div");
      notes.className = "detail-notes";
      addText(notes, "span", "NOTES", "detail-label");
      addText(notes, "p", job.notes || "No notes added.");
      content.append(notes);
      if (job.url) {
        const link = document.createElement("a");
        link.href = job.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.className = "button button-light detail-link";
        link.textContent = "Open job listing ↗";
        content.append(link);
      }
      byId("detail-edit").onclick = () => {
        byId("job-details-dialog").close();
        openJobDialog(job);
      };
      byId("job-details-dialog").showModal();
    } catch (error) { showToast(error.message); }
  }

  function showToast(message) {
    elements.toast.textContent = message;
    elements.toast.classList.add("show");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => elements.toast.classList.remove("show"), 2800);
  }

  async function deleteJob(job) {
    document.querySelectorAll(".action-menu").forEach((menu) => menu.remove());
    if (!window.confirm(`Remove ${job.title} at ${job.company} from your applications?`)) return;
    try {
      await api(`/jobs/${encodeURIComponent(job.id)}`, { method: "DELETE" });
      state.jobs = state.jobs.filter((item) => item.id !== job.id);
      renderJobs();
      showToast("Application removed.");
    } catch (error) { showToast(error.message); }
  }

  elements.loginTab.addEventListener("click", () => { window.location.hash = "#login"; });
  elements.registerTab.addEventListener("click", () => { window.location.hash = "#register"; });
  elements.authForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (state.loading) return;
    state.loading = true;
    elements.authSubmit.disabled = true;
    elements.authError.hidden = true;
    const endpoint = state.mode === "register" ? "/auth/register" : "/auth/login";
    try {
      const result = await api(endpoint, { method: "POST", body: JSON.stringify({ email: elements.email.value.trim(), password: elements.password.value }) });
      elements.password.value = "";
      await enterWorkspace(result.token, result.user);
    } catch (error) {
      elements.authError.textContent = error.message;
      elements.authError.hidden = false;
    } finally {
      state.loading = false;
      elements.authSubmit.disabled = false;
    }
  });

  [byId("top-add"), byId("empty-add")].forEach((button) => button.addEventListener("click", () => openJobDialog()));
  byId("cancel-dialog").addEventListener("click", () => elements.dialog.close());
  byId("job-dialog").querySelector(".close-dialog").addEventListener("click", () => elements.dialog.close());
  elements.jobForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const id = byId("job-id").value;
    const body = {
      title: byId("job-title").value.trim(), company: byId("job-company").value.trim(),
      location: byId("job-location").value.trim(), status: byId("job-status").value,
      url: byId("job-url").value.trim() || null,
      applied_on: byId("job-applied-on").value || null,
      notes: byId("job-notes").value.trim(),
    };
    if (!statuses.includes(body.status)) return;
    byId("save-job").disabled = true;
    elements.jobError.hidden = true;
    try {
      const result = await api(id ? `/jobs/${encodeURIComponent(id)}` : "/jobs", { method: id ? "PATCH" : "POST", body: JSON.stringify(body) });
      if (id) state.jobs = state.jobs.map((job) => job.id === id ? result.job : job);
      else state.jobs.unshift(result.job);
      renderJobs();
      elements.dialog.close();
      showToast(id ? "Your changes are saved." : "Application added to your pipeline.");
    } catch (error) {
      elements.jobError.textContent = error.message;
      elements.jobError.hidden = false;
    } finally { byId("save-job").disabled = false; }
  });
  elements.search.addEventListener("input", renderJobs);
  elements.status.addEventListener("change", renderJobs);
  async function logout() {
    try { await api("/auth/logout", { method: "POST" }); }
    catch (error) { showToast(error.message); }
    clearSession();
    window.location.hash = "#home";
    showLanding();
  }
  byId("logout-button").addEventListener("click", logout);
  byId("settings-logout").addEventListener("click", logout);
  byId("resume-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const file = byId("resume-file").files[0];
    const errorElement = byId("resume-error");
    if (!file) return;
    errorElement.hidden = true;
    if (file.size > 5 * 1024 * 1024) {
      errorElement.textContent = "Resume files must be 5 MiB or smaller.";
      errorElement.hidden = false;
      return;
    }
    const button = byId("upload-resume");
    button.disabled = true;
    const form = new FormData();
    form.append("file", file);
    try {
      const result = await api("/resumes", { method: "POST", body: form });
      state.resumes.unshift(result.resume);
      renderResumes();
      byId("resume-form").reset();
      showToast("Resume uploaded and checked.");
    } catch (error) {
      errorElement.textContent = error.message;
      errorElement.hidden = false;
    } finally { button.disabled = false; }
  });
  byId("resume-preview-close").addEventListener("click", () => byId("resume-preview-dialog").close());
  byId("resume-preview-done").addEventListener("click", () => byId("resume-preview-dialog").close());
  function resetAIConsent() {
    elements.aiConsent.checked = false;
    byId("ai-result").hidden = true;
    updateAIForm();
  }
  byId("ai-task").addEventListener("change", resetAIConsent);
  byId("ai-resume").addEventListener("change", resetAIConsent);
  byId("ai-job-description").addEventListener("input", resetAIConsent);
  elements.aiConsent.addEventListener("change", updateAIForm);
  elements.aiForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const task = byId("ai-task").value;
    const needsResume = task !== "job_description_analysis";
    const button = byId("run-ai");
    const errorElement = byId("ai-error");
    errorElement.hidden = true;
    button.disabled = true;
    const payload = {
      task,
      resume_id: needsResume ? byId("ai-resume").value : null,
      job_description: byId("ai-job-description").value.trim(),
      consent: elements.aiConsent.checked,
    };
    try {
      const response = await api("/ai/assist", {
        method: "POST", body: JSON.stringify(payload),
      });
      byId("ai-output").textContent = response.output;
      byId("ai-result").hidden = false;
    } catch (error) {
      errorElement.textContent = error.message;
      errorElement.hidden = false;
    } finally { updateAIForm(); }
  });
  byId("copy-ai-result").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(byId("ai-output").textContent);
      showToast("Draft copied.");
    } catch (_error) { showToast("Clipboard access is unavailable."); }
  });
  byId("matching-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = byId("run-matching");
    const errorElement = byId("matching-error");
    errorElement.hidden = true;
    button.disabled = true;
    byId("match-result").hidden = true;
    try {
      const response = await api("/matches/score", {
        method: "POST",
        body: JSON.stringify({
          job_description: byId("matching-description").value.trim(),
        }),
      });
      const match = response.match;
      byId("match-score").textContent = String(match.score);
      byId("match-count").textContent = `${match.matched_count} of ${match.signal_count}`;
      byId("match-limitations").textContent = match.limitations;
      const matched = byId("matched-signals");
      matched.replaceChildren();
      match.matched_signals.forEach((item) => {
        addText(matched, "li", `${item.signal} · ${item.category}`);
      });
      const missing = byId("missing-signals");
      missing.replaceChildren();
      match.not_found_signals.forEach((item) => {
        addText(missing, "li", `${item.signal} · ${item.category}`);
      });
      byId("match-result").hidden = false;
    } catch (error) {
      errorElement.textContent = error.message;
      errorElement.hidden = false;
    } finally { button.disabled = false; }
  });
  byId("matching-description").addEventListener("input", () => {
    byId("match-result").hidden = true;
  });
  byId("discovery-form").addEventListener("submit", (event) => {
    event.preventDefault();
    searchDiscovery(1);
  });
  byId("discovery-previous").addEventListener("click", () => searchDiscovery(Math.max(1, state.discoveryPage - 1)));
  byId("discovery-next").addEventListener("click", () => searchDiscovery(state.discoveryPage + 1));
  byId("profile-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = byId("save-profile");
    const errorElement = byId("profile-error");
    errorElement.hidden = true;
    button.disabled = true;
    const payload = {
      first_name: byId("profile-first-name").value.trim(),
      last_name: byId("profile-last-name").value.trim(),
      headline: byId("profile-headline").value.trim(),
      role_track: byId("profile-track").value,
      target_roles: splitList(byId("profile-roles").value),
      location: byId("profile-location").value.trim(),
      work_mode: byId("profile-work-mode").value,
      years_experience: Number(byId("profile-years").value || 0),
      skills: splitList(byId("profile-skills").value),
      teaching_subjects: splitList(byId("profile-subjects").value),
      preferred_locations: splitList(byId("profile-preferred-locations").value),
      bio: byId("profile-bio").value.trim(),
    };
    try {
      const response = await api("/profile", { method: "PUT", body: JSON.stringify(payload) });
      state.profile = response.profile;
      byId("profile-saved-at").textContent = `Last saved ${formatDate(response.profile.updated_at.slice(0, 10))}`;
      showToast("Your profile is saved.");
    } catch (error) {
      errorElement.textContent = error.message;
      errorElement.hidden = false;
    } finally { button.disabled = false; }
  });
  byId("job-details-close").addEventListener("click", () => byId("job-details-dialog").close());
  byId("detail-done").addEventListener("click", () => byId("job-details-dialog").close());
  byId("job-details-dialog").addEventListener("close", () => {
    if (window.location.hash.startsWith("#applications/")) window.location.hash = "#applications";
  });
  window.addEventListener("hashchange", handleRoute);
  document.addEventListener("click", (event) => {
    if (!event.target.closest(".row-actions")) document.querySelectorAll(".action-menu").forEach((menu) => menu.remove());
  });

  const today = new Intl.DateTimeFormat(undefined, { weekday: "short", month: "short", day: "numeric" }).format(new Date());
  byId("today-label").textContent = today;
  api("/health").catch(() => showToast("API is not available right now."));
  handleRoute();
})();
