(() => {
  const platformLabels = {
    instagram: "Instagram",
    telegram: "Telegram",
    linkedin: "LinkedIn",
    vk: "VK",
    facebook: "Facebook",
    twitter: "Twitter/X",
    youtube: "YouTube",
    max: "MAX",
  };

  const q = (selector) => document.querySelector(selector);

  const escapeHtml = (value) =>
    String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#39;");

  const setStatus = (el, message, isError = false) => {
    if (!el) return;
    el.textContent = message || "";
    el.classList.toggle("error", Boolean(isError));
  };

  const setLoading = (button, isLoading, loadingText) => {
    if (!button) return;
    if (!button.dataset.defaultText) {
      button.dataset.defaultText = button.textContent || "";
    }
    button.classList.toggle("loading", Boolean(isLoading));
    button.disabled = Boolean(isLoading);
    button.textContent = isLoading ? loadingText : button.dataset.defaultText;
  };

  const renderHtml = (container, html) => {
    if (!container) return;
    container.classList.remove("empty");
    container.innerHTML = html;
  };

  const apiPost = async (path, payload) => {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      let details = "";
      try {
        const err = await response.json();
        details = err?.detail ? `: ${JSON.stringify(err.detail)}` : "";
      } catch {
        details = "";
      }
      throw new Error(`HTTP ${response.status}${details}`);
    }

    return response.json();
  };

  const initGenerateForm = () => {
    const form = q("#generate-form");
    const result = q("#generate-result");
    const status = q("#generate-status");
    if (!form || !result || !status) return;

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const submit = form.querySelector("button[type='submit']");
      const topic = form.topic.value.trim();
      const platforms = Array.from(form.querySelectorAll("input[name='platforms']:checked")).map((el) => el.value);

      if (!topic) {
        setStatus(status, "Добавьте тему поста.", true);
        return;
      }

      const payload = {
        topic,
        platforms: platforms.length ? platforms : ["instagram"],
        tone: form.tone.value,
        goal: form.goal.value,
        length: "medium",
        add_emojis: true,
        add_hashtags: true,
        add_cta: true,
      };

      setStatus(status, "Генерируем варианты...");
      setLoading(submit, true, "Генерация...");

      try {
        const data = await apiPost("/api/v1/ai/generate", payload);
        const variants = Array.isArray(data.variants) ? data.variants : [];
        const hashtags = Array.isArray(data.hashtags) ? data.hashtags : [];
        const cta = data.suggested_cta ? `<p><strong>CTA:</strong> ${escapeHtml(data.suggested_cta)}</p>` : "";

        const variantsHtml = variants.length
          ? `<ol>${variants.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ol>`
          : "<p>Варианты не получены.</p>";

        const hashtagsHtml = hashtags.length
          ? `<p><strong>Хэштеги:</strong> ${hashtags.map((tag) => `<code>${escapeHtml(tag)}</code>`).join(" ")}</p>`
          : "";

        renderHtml(result, `${variantsHtml}${hashtagsHtml}${cta}`);
        setStatus(status, "Готово. Можно менять тему и запускать снова.");
      } catch (error) {
        setStatus(status, `Ошибка генерации: ${error.message}`, true);
      } finally {
        setLoading(submit, false);
      }
    });
  };

  const initAdaptForm = () => {
    const form = q("#adapt-form");
    const result = q("#adapt-result");
    const status = q("#adapt-status");
    if (!form || !result || !status) return;

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const submit = form.querySelector("button[type='submit']");
      const content = form.content.value.trim();

      if (!content) {
        setStatus(status, "Добавьте исходный текст.", true);
        return;
      }

      setStatus(status, "Адаптируем под выбранную площадку...");
      setLoading(submit, true, "Адаптация...");

      try {
        const data = await apiPost("/api/v1/ai/adapt", {
          content,
          from_platform: form.from_platform.value,
          to_platform: form.to_platform.value,
        });

        const variant = Array.isArray(data.variants) && data.variants.length ? data.variants[0] : "Ответ пуст";
        const from = platformLabels[form.from_platform.value] || form.from_platform.value;
        const to = platformLabels[form.to_platform.value] || form.to_platform.value;

        renderHtml(
          result,
          `<p><strong>${escapeHtml(from)} -> ${escapeHtml(to)}</strong></p><p>${escapeHtml(variant)}</p>`
        );
        setStatus(status, "Готово. Попробуйте другую связку каналов.");
      } catch (error) {
        setStatus(status, `Ошибка адаптации: ${error.message}`, true);
      } finally {
        setLoading(submit, false);
      }
    });
  };

  const initIdeasForm = () => {
    const form = q("#ideas-form");
    const result = q("#ideas-result");
    const status = q("#ideas-status");
    if (!form || !result || !status) return;

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const submit = form.querySelector("button[type='submit']");
      const niche = form.niche.value.trim();

      if (!niche) {
        setStatus(status, "Укажите нишу или продукт.", true);
        return;
      }

      setStatus(status, "Собираем контент-план...");
      setLoading(submit, true, "Планируем...");

      try {
        const data = await apiPost("/api/v1/ai/ideas", {
          niche,
          period: form.period.value,
        });

        const ideas = Array.isArray(data.ideas) ? data.ideas : [];
        if (!ideas.length) {
          renderHtml(result, "<p>Идеи не получены.</p>");
          setStatus(status, "Сервис вернул пустой ответ.", true);
          return;
        }

        const limit = ideas.slice(0, Math.min(ideas.length, 10));
        const items = limit
          .map((idea) => {
            const platform = platformLabels[idea.recommended_platform] || idea.recommended_platform || "-";
            return `<li>
              <strong>День ${escapeHtml(idea.day)}</strong>: ${escapeHtml(idea.topic)}<br />
              <span>${escapeHtml(idea.description)}</span><br />
              <em>${escapeHtml(idea.content_type)} | ${escapeHtml(platform)}</em>
            </li>`;
          })
          .join("");

        renderHtml(result, `<ol>${items}</ol>`);
        setStatus(status, `Готово. Получено идей: ${ideas.length}.`);
      } catch (error) {
        setStatus(status, `Ошибка планирования: ${error.message}`, true);
      } finally {
        setLoading(submit, false);
      }
    });
  };

  const initReveal = () => {
    const items = Array.from(document.querySelectorAll(".reveal"));
    if (!items.length || !("IntersectionObserver" in window)) {
      items.forEach((el) => el.classList.add("visible"));
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.18 }
    );

    items.forEach((el) => observer.observe(el));
  };

  const initYear = () => {
    const yearEl = q("#year");
    if (yearEl) yearEl.textContent = String(new Date().getFullYear());
  };

  document.addEventListener("DOMContentLoaded", () => {
    initGenerateForm();
    initAdaptForm();
    initIdeasForm();
    initReveal();
    initYear();
  });
})();
