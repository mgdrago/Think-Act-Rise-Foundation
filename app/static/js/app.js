(() => {
  const stateSelect = document.getElementById("stateSelect");
  const districtSelect = document.getElementById("districtSelect");
  const complexSelect = document.getElementById("complexSelect");
  const establishmentGroup = document.getElementById("establishmentGroup");
  const establishmentSelect = document.getElementById("establishmentSelect");
  const courtSelect = document.getElementById("courtSelect");
  const courtsSummary = document.getElementById("courtsSummary");
  const causeDateInput = document.getElementById("causeDate");
  const flashMessage = document.getElementById("flashMessage");
  const progressSummary = document.getElementById("progressSummary");
  const captchaImage = document.getElementById("captchaImage");
  const captchaInput = document.getElementById("captchaInput");
  const refreshCaptchaBtn = document.getElementById("refreshCaptchaBtn");
  const downloadSingleBtn = document.getElementById("downloadSingleBtn");
  const downloadAllBtn = document.getElementById("downloadAllBtn");
  const includeAllCheckbox = document.getElementById("includeAllCourts");
  const pdfList = document.getElementById("pdfList");
  const resultsPanel = document.getElementById("resultsPanel");
  const rawHtmlContainer = document.getElementById("rawHtmlContainer");
  const rawHtml = document.getElementById("rawHtml");

  let sessionId = null;
  let isBootstrapping = false;
  let courtsCache = [];
  downloadAllBtn.disabled = true;

  const endpoints = {
    session: "/api/session",
    districts: (stateCode) =>
      `/api/districts?session_id=${sessionId}&state_code=${encodeURIComponent(
        stateCode
      )}`,
    complexes: (stateCode, districtCode) =>
      `/api/court-complexes?session_id=${sessionId}&state_code=${encodeURIComponent(
        stateCode
      )}&district_code=${encodeURIComponent(districtCode)}`,
    establishments: (stateCode, districtCode, complexCode) =>
      `/api/establishments?session_id=${sessionId}&state_code=${encodeURIComponent(
        stateCode
      )}&district_code=${encodeURIComponent(
        districtCode
      )}&court_complex_code=${encodeURIComponent(complexCode)}`,
    courts: (stateCode, districtCode, complexCode, establishmentCode) => {
      const url = new URL("/api/courts", window.location.origin);
      url.searchParams.set("session_id", sessionId);
      url.searchParams.set("state_code", stateCode);
      url.searchParams.set("district_code", districtCode);
      url.searchParams.set("court_complex_code", complexCode);
      if (establishmentCode) {
        url.searchParams.set("establishment_code", establishmentCode);
      }
      return url.toString().replace(window.location.origin, "");
    },
    causeList: "/api/cause-list",
    captcha: `/api/captcha`,
  };

  const formatISODate = (dateObj) =>
    dateObj.toISOString().split("T")[0];

  const configureDateBounds = () => {
    const today = new Date();
    const minDate = new Date(today);
    minDate.setDate(minDate.getDate() - 7);
    const maxDate = new Date(today);
    maxDate.setDate(maxDate.getDate() + 30);

    causeDateInput.min = formatISODate(minDate);
    causeDateInput.max = formatISODate(maxDate);
    causeDateInput.value = formatISODate(today);
  };

  const flash = (message, type = "info") => {
    flashMessage.textContent = message || "";
    flashMessage.className = "";
    if (message) {
      flashMessage.classList.add(type);
    }
  };

  const setLoading = (element, loading) => {
    if (!element) return;
    element.disabled = Boolean(loading);
    if (loading) {
      element.setAttribute("data-loading", "true");
    } else {
      element.removeAttribute("data-loading");
    }
  };

  const populateSelect = (select, items, valueKey, labelKey, placeholder) => {
    select.innerHTML = "";
    if (placeholder) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = placeholder;
      select.appendChild(option);
    }
    (items || []).forEach((item) => {
      const option = document.createElement("option");
      option.value = item[valueKey];
      option.textContent = item[labelKey];
      if (item.requires_establishment !== undefined) {
        option.dataset.requiresEstablishment = String(item.requires_establishment);
        option.dataset.establishments = (item.establishment_codes || []).join(",");
      }
      select.appendChild(option);
    });
    select.disabled = !(items && items.length);
  };

  const fetchJson = async (url, options) => {
    const response = await fetch(url, options);
    if (!response.ok) {
      let detail = `Request failed with status ${response.status}`;
      try {
        const payload = await response.json();
        detail = payload.detail || detail;
      } catch {
        detail = await response.text();
      }
      throw new Error(detail);
    }
    return response.json();
  };

  const bootstrap = async () => {
    if (isBootstrapping) {
      return;
    }
    isBootstrapping = true;
    try {
      flash("Initialising session with eCourts…", "info");
      const data = await fetchJson(endpoints.session, { method: "POST" });
      sessionId = data.session_id;
      populateSelect(stateSelect, data.states, "code", "name", "Select state");
      updateCaptcha(data.captcha.image);
      flash("Connected. Choose a state to begin.", "success");
    } catch (error) {
      console.error(error);
      flash(
        "Unable to reach the eCourts service. Please retry in a moment.",
        "error"
      );
    } finally {
      isBootstrapping = false;
    }
  };

  const updateCaptcha = (dataUri) => {
    if (dataUri) {
      captchaImage.src = dataUri;
    }
    captchaInput.value = "";
    captchaInput.focus();
  };

  const resetAfterStateChange = (level = "state") => {
    if (level === "state") {
      populateSelect(districtSelect, [], "code", "name", "Select district");
    }
    populateSelect(complexSelect, [], "code", "name", "Select court complex");
    populateSelect(establishmentSelect, [], "code", "name", "Select establishment");
    establishmentGroup.classList.add("hidden");
    courtsCache = [];
    populateSelect(courtSelect, [], "value", "label", "Select court");
    courtsSummary.textContent = "";
  };

  const handleStateChange = async (event) => {
    const stateCode = event.target.value;
    resetAfterStateChange("state");
    if (!stateCode) {
      districtSelect.disabled = true;
      return;
    }
    try {
      setLoading(districtSelect, true);
      flash("Loading districts…", "info");
      const data = await fetchJson(endpoints.districts(stateCode));
      populateSelect(districtSelect, data.districts, "code", "name", "Select district");
      flash("", "info");
    } catch (error) {
      console.error(error);
      flash("Unable to fetch districts. Please try again.", "error");
    } finally {
      setLoading(districtSelect, false);
    }
  };

  const handleDistrictChange = async () => {
    const stateCode = stateSelect.value;
    const districtCode = districtSelect.value;
    resetAfterStateChange("district");
    if (!stateCode || !districtCode) {
      complexSelect.disabled = true;
      return;
    }
    try {
      setLoading(complexSelect, true);
      flash("Fetching court complexes…", "info");
      const data = await fetchJson(
        endpoints.complexes(stateCode, districtCode)
      );
      populateSelect(
        complexSelect,
        data.complexes,
        "code",
        "name",
        "Select court complex"
      );
      flash("", "info");
    } catch (error) {
      console.error(error);
      flash("Unable to fetch court complexes. Please try again.", "error");
    } finally {
      setLoading(complexSelect, false);
    }
  };

  const handleComplexChange = async () => {
    const selectOption =
      complexSelect.options[complexSelect.selectedIndex];
    establishmentGroup.classList.add("hidden");
    populateSelect(establishmentSelect, [], "code", "name", "Select establishment");

    if (!selectOption || !selectOption.value) {
      populateSelect(courtSelect, [], "value", "label", "Select court");
      return;
    }

    const requiresEstablishment =
      selectOption.dataset.requiresEstablishment === "true";
    if (requiresEstablishment) {
      try {
        setLoading(establishmentSelect, true);
        establishmentGroup.classList.remove("hidden");
        flash("Fetching establishments…", "info");
        const data = await fetchJson(
          endpoints.establishments(
            stateSelect.value,
            districtSelect.value,
            selectOption.value
          )
        );
        populateSelect(
          establishmentSelect,
          data.establishments,
          "code",
          "name",
          "Select establishment"
        );
        flash("", "info");
      } catch (error) {
        console.error(error);
        flash("Unable to fetch establishments. Please try again.", "error");
      } finally {
        setLoading(establishmentSelect, false);
      }
    } else {
      await loadCourts();
    }
  };

  const loadCourts = async () => {
    const stateCode = stateSelect.value;
    const districtCode = districtSelect.value;
    const complexCode = complexSelect.value;
    const establishmentCode =
      establishmentGroup.classList.contains("hidden")
        ? null
        : establishmentSelect.value;

    if (!stateCode || !districtCode || !complexCode) {
      return;
    }
    if (!establishmentGroup.classList.contains("hidden") && !establishmentCode) {
      populateSelect(courtSelect, [], "value", "label", "Select court");
      return;
    }

    try {
      setLoading(courtSelect, true);
      flash("Loading courts…", "info");
      const data = await fetchJson(
        endpoints.courts(stateCode, districtCode, complexCode, establishmentCode)
      );
      courtsCache = data.courts || [];
      populateSelect(courtSelect, courtsCache, "value", "label", "Select court");
      courtsSummary.textContent = courtsCache.length
        ? `${courtsCache.length} courts available`
        : "";
      flash("", "info");
    } catch (error) {
      console.error(error);
      flash("Unable to fetch courts. Please try again.", "error");
    } finally {
      setLoading(courtSelect, false);
    }
  };

  const handleEstablishmentChange = async () => {
    await loadCourts();
  };

  const renderPdfLinks = (pdfs) => {
    pdfList.innerHTML = "";
    if (!pdfs || !pdfs.length) {
      const li = document.createElement("li");
      li.textContent = "No PDF links were returned by the portal.";
      pdfList.appendChild(li);
      return;
    }
    pdfs.forEach((pdf) => {
      const li = document.createElement("li");
      const link = document.createElement("a");
      link.href = pdf.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = pdf.title || "Download PDF";

      const icon = document.createElement("span");
      icon.textContent = "⬇";
      icon.setAttribute("aria-hidden", "true");

      li.appendChild(link);
      li.appendChild(icon);
      pdfList.appendChild(li);
    });
  };

  const renderRawHtml = (html) => {
    if (!html) {
      rawHtmlContainer.classList.add("hidden");
      rawHtml.innerHTML = "";
      return;
    }
    rawHtmlContainer.classList.remove("hidden");
    rawHtml.innerHTML = DOMPurify.sanitize(html);
  };

  const updateProgress = (payload) => {
    if (!payload) {
      progressSummary.innerHTML = "";
      return;
    }
    const { processed_courts, total_courts, failed_courts } = payload;
    const pieces = [];
    if (total_courts > 1) {
      pieces.push(
        `Processed <strong>${processed_courts}</strong> of <strong>${total_courts}</strong> courts.`
      );
    }
    if (failed_courts && failed_courts.length) {
      pieces.push(`${failed_courts.length} courts pending.`);
    }
    progressSummary.innerHTML = pieces.join(" ");
    downloadAllBtn.textContent =
      failed_courts && failed_courts.length
        ? "Continue Complex-wide Download"
        : "Start Complex-wide Download";
  };

  const handleDownload = async (includeAll) => {
    if (!sessionId) {
      await bootstrap();
      if (!sessionId) return;
    }
    if (includeAll && !includeAllCheckbox.checked) {
      flash("Enable the complex-wide option before starting bulk download.", "error");
      includeAllCheckbox.focus();
      return;
    }
    const courtOption = courtSelect.options[courtSelect.selectedIndex];
    if (!includeAll && !courtOption?.value) {
      flash("Please select a court first.", "error");
      courtSelect.focus();
      return;
    }
    if (!captchaInput.value.trim()) {
      flash("Captcha is required.", "error");
      captchaInput.focus();
      return;
    }

    const body = {
      session_id: sessionId,
      state_code: stateSelect.value,
      district_code: districtSelect.value,
      court_complex_code: complexSelect.value,
      establishment_code: establishmentGroup.classList.contains("hidden")
        ? null
        : establishmentSelect.value || null,
      court_value: includeAll ? (courtOption?.value || "") : courtOption.value,
      court_name: includeAll
        ? (courtOption?.textContent || "")
        : courtOption.textContent,
      cause_list_date: causeDateInput.value,
      captcha_code: captchaInput.value.trim(),
      list_type: document.querySelector("input[name='listType']:checked").value,
      include_all_courts: includeAll,
    };

    try {
      setLoading(downloadSingleBtn, true);
      setLoading(downloadAllBtn, true);
      flash("Contacting eCourts…", "info");
      const result = await fetchJson(endpoints.causeList, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });

      if (result.captcha?.image) {
        updateCaptcha(result.captcha.image);
      }

      updateProgress(result);

      if (result.success) {
        flash(result.message || "Cause list fetched successfully.", "success");
        renderPdfLinks(result.pdf_links);
        renderRawHtml(result.html);
        resultsPanel.classList.remove("hidden");
      } else {
        flash(result.message || "Unable to fetch the cause list.", "error");
      }
    } catch (error) {
      console.error(error);
      flash(error.message || "Unexpected error fetching cause list.", "error");
    } finally {
      setLoading(downloadSingleBtn, false);
      setLoading(downloadAllBtn, false);
    }
  };

  const refreshCaptcha = async () => {
    if (!sessionId) {
      await bootstrap();
      if (!sessionId) return;
    }
    try {
      const url = new URL(endpoints.captcha, window.location.origin);
      url.searchParams.set("session_id", sessionId);
      const data = await fetchJson(url.toString().replace(window.location.origin, ""));
      updateCaptcha(data.captcha.image);
      flash("Captcha refreshed.", "info");
    } catch (error) {
      console.error(error);
      flash("Unable to refresh captcha.", "error");
    }
  };

  stateSelect.addEventListener("change", handleStateChange);
  districtSelect.addEventListener("change", handleDistrictChange);
  complexSelect.addEventListener("change", handleComplexChange);
  establishmentSelect.addEventListener("change", handleEstablishmentChange);
  downloadSingleBtn.addEventListener("click", () => handleDownload(false));
  downloadAllBtn.addEventListener("click", () => handleDownload(true));
  refreshCaptchaBtn.addEventListener("click", refreshCaptcha);
  includeAllCheckbox.addEventListener("change", () => {
    downloadAllBtn.disabled = !includeAllCheckbox.checked;
    updateProgress(null);
    downloadAllBtn.textContent = includeAllCheckbox.checked
      ? "Start Complex-wide Download"
      : "Start Complex-wide Download";
  });

  configureDateBounds();
  bootstrap();
})();
