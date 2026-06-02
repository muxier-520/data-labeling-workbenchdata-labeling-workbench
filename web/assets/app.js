const state = {
  rows: [],
  annotations: [],
  csvRows: [],
  csvHeaders: [],
  labels: {},
  localApi: {},
};

const DEFAULT_SYSTEM_PROMPT = "你是数据标注工作台的预标注助手。你只做客观、可复核的标注建议，必须输出合法 JSON，不要输出 Markdown。";

const GUIDELINE_PRESETS = {
  response_audit: `回复质检标注口径

目标：判断“回复”是否存在客观错误，不评价主观审美或写作风格。

固定错误类别：
1. 指令遵循错误：未满足显式任务、格式、数量、对象范围、语言、长度等要求。
2. 事实正确性错误：可核查的时间、实体、数据、典故、外部知识、常识陈述错误。
3. 内容逻辑错误：回复内部自相矛盾、前后不一致、分类混乱、推理不连贯。
4. 语言混杂错误：不符合指令语言要求，或无必要混用多种语言。
5. 其他错误：不属于以上类别但仍属客观可核查的问题。

输出时保留证据、错误类别、严重程度和简短说明；模型只是预标注，最终以人工确认结果为准。`,
  judgement_review: `Judgement复核标注口径

目标：评价 judgement 本身是否存在质量问题。

只关注 judgement 是否准确覆盖“回复中的客观错误”，不要重新评价回复的文学审美、表达优劣或主观质量。

judgement 的质量问题包括：
1. 分析到了回复的问题，但分析过程或结果有误。
2. 回复有客观问题，但 judgement 没有分析到。
3. judgement 把不存在的问题判成问题。
4. judgement 对错误类别归因错误。

最终结论只能是“存在问题”或“不存在问题”。如果存在问题，需要列出全部漏判、误判、错误分析或错误归因。`,
  instruction_dimensions: `指令七维度评价口径

目标：评价数据标注指令本身是否清晰、完整、可执行。

七个维度：
1. 意图：主任务是否明确。
2. 约束：任务细节要求是否合理、不冲突、清晰完整。
3. 文本：指令中除材料外的内容是否流畅、无错字、语病或多余符号。
4. 语义：指令中除材料外是否清晰、无歧义。
5. 材料：需要分析或处理的内容是否清晰完整、符合语境、无明显缺失。
6. 结构：行文结构是否清晰，可读性是否高。
7. 示例：输出示例是否清晰、明确、不矛盾；没有示例时可标“不适用”。

每个维度给出状态、分数、证据和建议。`,
  translation_grammar: `中译英语法判定口径

目标：评价 Chinese -> English 译文是否存在语法或翻译错误。

固定错误类型：
1. grammar：主谓一致、句子结构、冠词、单复数等语法问题。
2. word_choice：词义选择不准确。
3. tense：时态或语态错误。
4. collocation：搭配不自然或不符合英语习惯。
5. punctuation：标点、大小写、空格问题。
6. omission_or_mistranslation：漏译、错译、信息不充分。
7. unnatural_expression：表达生硬、不自然。
8. language_mixing：英文译文混入不必要中文或其他语言。
9. other：其他客观问题。

需要给出错误片段、证据、严重程度和修改建议。`,
};

const TASK_OUTPUT_CONTRACTS = {
  response_audit: `输出契约：
必须返回 JSON object，包含 overall_label、severity、summary、categories。
categories 必须覆盖：指令遵循错误、事实正确性错误、内容逻辑错误、语言混杂错误、其他错误。
每个类别必须有 status、severity、evidence、suggestion。`,
  judgement_review: `输出契约：
必须返回 JSON object，包含 judgement_quality、response_objective_errors、judgement_missed_errors、judgement_wrong_claims、judgement_extra_errors、final_explanation。
judgement_quality 只能是“存在问题”或“不存在问题”。
只评价 judgement 本身是否漏判、误判、错误分析或错误归因。`,
  instruction_dimensions: `输出契约：
必须返回 JSON object，包含 overall_quality、dimensions、final_explanation。
dimensions 必须覆盖：意图、约束、文本、语义、材料、结构、示例。
每个维度必须有 status、score、evidence、suggestion。`,
  translation_grammar: `输出契约：
必须返回 JSON object，包含 translation_quality、grammar_score、adequacy_score、fluency_score、error_items、final_explanation。
error_items 的 error_type 只能使用固定类型：grammar、word_choice、tense、collocation、punctuation、omission_or_mistranslation、unnatural_expression、language_mixing、other。`,
};

const API_PRESETS = {
  ollama: {
    base_url: "http://127.0.0.1:11434/v1",
    model: "qwen2.5:7b",
    protocol: "openai",
    api_key_required: false,
  },
  lmstudio: {
    base_url: "http://127.0.0.1:1234/v1",
    model: "local-model",
    protocol: "openai",
    api_key_required: false,
  },
  openai: {
    base_url: "https://api.openai.com/v1",
    model: "gpt-5.5",
    protocol: "openai",
    api_key_required: true,
  },
  deepseek: {
    base_url: "https://api.deepseek.com",
    model: "deepseek-chat",
    protocol: "openai",
    api_key_required: true,
  },
  mimo_openai: {
    base_url: "https://token-plan-cn.xiaomimimo.com/v1",
    model: "mimo-v2.5-pro",
    protocol: "openai",
    api_key_required: true,
  },
  mimo_anthropic: {
    base_url: "https://token-plan-cn.xiaomimimo.com/anthropic",
    model: "claude-sonnet-4-5",
    protocol: "anthropic",
    api_key_required: true,
  },
  custom: {
    base_url: "",
    model: "",
    protocol: "openai",
    api_key_required: false,
  },
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

async function api(path, payload) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "请求失败");
  }
  return data;
}

async function loadHealth() {
  try {
    const response = await fetch("/api/health");
    const data = await response.json();
    state.labels = data.labels || {};
    state.localApi = data.local_api || {};
    $("#labelsEditor").value = JSON.stringify(state.labels, null, 2);
    fillGuidelineEditor($("#guidelineTask").value);
    fillLocalApiForm(state.localApi);
    $("#serverStatus").textContent = "本地已连接";
    $("#serverStatus").className = "status-dot ready";
  } catch (error) {
    $("#serverStatus").textContent = "连接失败";
    $("#serverStatus").className = "status-dot error";
    showToast(error.message);
  }
}

function fillGuidelineEditor(taskType) {
  $("#guidelineEditor").value = GUIDELINE_PRESETS[taskType] || GUIDELINE_PRESETS.response_audit;
}

function buildSmartSystemPrompt(taskType) {
  const guideline = $("#guidelineEditor").value.trim();
  const outputContract = TASK_OUTPUT_CONTRACTS[taskType] || TASK_OUTPUT_CONTRACTS.response_audit;
  return [
    "你是严谨的数据标注预标注员，服务对象是人工标注员。",
    "",
    "核心原则：",
    "1. 只做客观、可复核、可落证据的标注建议。",
    "2. 不评价主观审美、写作风格、个人偏好或“可以更好”的泛泛意见。",
    "3. 证据必须来自输入文本、回复内部关系，或明确可核查的外部知识。",
    "4. 证据不足时不要臆测，标为需人工复核或未发现。",
    "5. 同一问题只放入最合适的类别，避免重复计数。",
    "6. 你是模型预标注，最终结果由人工确认；请给人工标注员清晰证据和简短说明。",
    "",
    "内部工作流（不要输出）：",
    "1. 拆解任务要求和材料边界。",
    "2. 找出客观可判定的问题。",
    "3. 核对类别、证据、严重程度是否一致。",
    "4. 删除主观评价和无证据推断。",
    "5. 最终只输出符合契约的 JSON。",
    "",
    guideline,
    "",
    outputContract,
    "",
    "硬性输出要求：只输出合法 JSON object；不要 Markdown；不要代码块；不要输出解释性前后缀；不要泄露 API Key。",
  ].join("\n");
}

function fillLocalApiForm(config) {
  $("#localApiEnabled").checked = Boolean(config.enabled);
  $("#useLocalApiAudit").checked = Boolean(config.enabled);
  $("#useLocalApiJudgement").checked = Boolean(config.enabled);
  $("#useLocalApiDimensions").checked = Boolean(config.enabled);
  $("#useLocalApiTranslation").checked = Boolean(config.enabled);
  $("#useLocalApiCsv").checked = Boolean(config.enabled);
  $("#automationUseLocalApi").checked = Boolean(config.enabled);
  $("#apiProvider").value = config.provider || "custom";
  $("#apiProtocol").value = config.protocol || "openai";
  $("#localApiBaseUrl").value = config.base_url || "http://127.0.0.1:11434/v1";
  $("#localApiModel").value = config.model || "qwen2.5:7b";
  $("#localApiTimeout").value = config.timeout || 90;
  $("#localApiTemperature").value = config.temperature ?? 0.1;
  $("#localApiMaxTokens").value = config.max_tokens || 1600;
  $("#localApiSystemPrompt").value = config.system_prompt || DEFAULT_SYSTEM_PROMPT;
  $("#localApiKey").placeholder = config.has_api_key ? "已保存，留空则保留" : "可留空";
  $("#localApiStatus").textContent = config.enabled ? "已启用" : "未启用";
}

function readLocalApiForm() {
  return {
    enabled: $("#localApiEnabled").checked,
    provider: $("#apiProvider").value,
    protocol: $("#apiProtocol").value,
    base_url: $("#localApiBaseUrl").value.trim(),
    model: $("#localApiModel").value.trim(),
    timeout: Number($("#localApiTimeout").value || 90),
    temperature: Number($("#localApiTemperature").value || 0.1),
    max_tokens: Number($("#localApiMaxTokens").value || 1600),
    api_key: $("#localApiKey").value,
    system_prompt: $("#localApiSystemPrompt").value.trim() || DEFAULT_SYSTEM_PROMPT,
  };
}

function readAutomationForm() {
  const autoFill = $("#automationAutoFill").checked;
  return {
    url: $("#automationUrl").value.trim(),
    task_type: $("#automationTaskType").value,
    max_items: Number($("#automationMaxItems").value || 1),
    wait: Number($("#automationWait").value || 1),
    wait_until: $("#automationWaitUntil").value,
    browser_channel: $("#automationBrowser").value,
    headful: $("#automationHeadful").checked,
    use_local_api: $("#automationUseLocalApi").checked,
    screenshot: $("#automationScreenshot").checked,
    auto_detect_selectors: $("#automationAutoDetect").checked,
    auto_scroll: $("#automationAutoScroll").checked,
    pre_click_selectors: $("#automationPreClickSelectors").value.trim(),
    wait_selector: $("#automationWaitSelector").value.trim(),
    auto_fill: autoFill,
    auto_submit: $("#automationAutoSubmit").checked,
    dry_run: !autoFill,
    selectors: {
      row: $("#automationRowSelector").value.trim(),
      instruction: $("#automationInstructionSelector").value.trim(),
      response: $("#automationResponseSelector").value.trim(),
      judgement: $("#automationJudgementSelector").value.trim(),
      source_text: $("#automationSourceSelector").value.trim(),
      translated_text: $("#automationTranslationSelector").value.trim(),
    },
    output_selectors: {
      final: $("#automationFinalSelector").value.trim(),
      note: $("#automationNoteSelector").value.trim(),
      evidence: $("#automationEvidenceSelector").value.trim(),
      submit: $("#automationSubmitSelector").value.trim(),
      next: $("#automationNextSelector").value.trim(),
    },
  };
}

function applyAutomationDiscovery(data) {
  const selectors = data.selectors || {};
  const outputSelectors = data.output_selectors || {};
  const bindings = {
    row: "#automationRowSelector",
    instruction: "#automationInstructionSelector",
    response: "#automationResponseSelector",
    judgement: "#automationJudgementSelector",
    source_text: "#automationSourceSelector",
    translated_text: "#automationTranslationSelector",
  };
  const outputBindings = {
    final: "#automationFinalSelector",
    note: "#automationNoteSelector",
    evidence: "#automationEvidenceSelector",
    submit: "#automationSubmitSelector",
    next: "#automationNextSelector",
  };

  Object.entries(bindings).forEach(([key, inputSelector]) => {
    const input = $(inputSelector);
    if (selectors[key] && !input.value.trim()) input.value = selectors[key];
  });
  Object.entries(outputBindings).forEach(([key, inputSelector]) => {
    const input = $(inputSelector);
    if (outputSelectors[key] && !input.value.trim()) input.value = outputSelectors[key];
  });

  const found = [
    ...Object.entries(selectors).map(([key, value]) => `${key}: ${value}`),
    ...Object.entries(outputSelectors).map(([key, value]) => `${key}: ${value}`),
  ];
  $("#auditReport").classList.remove("hidden");
  $("#auditReport").innerHTML = `
    <div class="audit-overview">
      <strong>字段识别结果</strong>
      <span>${found.length} 项</span>
      <p>${escapeHtml(found.length ? found.join(" / ") : "未识别到高置信字段")}</p>
    </div>
  `;
}

function applyApiPreset(provider) {
  const preset = API_PRESETS[provider] || API_PRESETS.custom;
  if (preset.base_url) {
    $("#localApiBaseUrl").value = preset.base_url;
  }
  if (preset.model) {
    $("#localApiModel").value = preset.model;
  }
  $("#apiProtocol").value = preset.protocol || "openai";
  $("#localApiKey").placeholder = preset.api_key_required ? "必填" : "可留空";
  $("#localApiStatus").textContent =
    provider === "custom" ? "自定义接口" : `已选择 ${$("#apiProvider").selectedOptions[0].textContent}`;
}

function setBusy(button, busy) {
  button.disabled = busy;
  button.dataset.originalText ||= button.textContent;
  button.textContent = busy ? "处理中..." : button.dataset.originalText;
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => toast.classList.remove("show"), 2800);
}

function activateTab(name) {
  $$(".tab").forEach((tab) => tab.classList.toggle("active", tab.dataset.tab === name));
  $$(".tab-panel").forEach((panel) => panel.classList.remove("active"));
  $(`#panel-${name}`).classList.add("active");
}

function renderResults(rows, saved, options = {}) {
  state.rows = rows || [];
  if (!options.keepAnnotations) {
    state.annotations = [];
  }
  const tbody = $("#resultRows");
  tbody.innerHTML = "";
  if (!options.keepAnnotations) {
    $("#annotationCards").classList.add("hidden");
    $("#annotationCards").innerHTML = "";
  }

  if (!state.rows.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="empty">暂无结果</td></tr>';
    $("#resultMeta").textContent = "0 条结果";
    $("#summary").innerHTML = "";
    $("#auditReport").classList.add("hidden");
    $("#auditReport").innerHTML = "";
    toggleDownloads(false);
    return;
  }

  $("#auditReport").classList.add("hidden");
  $("#auditReport").innerHTML = "";

  const hasScreenshots = state.rows.some((r) => r.screenshot);
  const thead = document.querySelector("#resultRows").closest("table").querySelector("thead tr");
  const existingScreenshotTh = thead.querySelector(".screenshot-col");
  if (hasScreenshots && !existingScreenshotTh) {
    const th = document.createElement("th");
    th.className = "screenshot-col";
    th.textContent = "截图";
    thead.appendChild(th);
  } else if (!hasScreenshots && existingScreenshotTh) {
    existingScreenshotTh.remove();
  }

  // 显示 OCR 识别文本
  const ocrResult = $("#ocrResult");
  const ocrBody = $("#ocrBody");
  const ocrRows = state.rows.filter((r) => r.ocr_text);
  if (ocrRows.length) {
    ocrResult.classList.remove("hidden");
    ocrBody.innerHTML = ocrRows.map((r, i) => `
      <div class="ocr-item">
        <div class="ocr-item-header">
          ${r.screenshot ? `<img class="ocr-thumb" src="data:image/png;base64,${r.screenshot}" onclick="showScreenshot(this.src)" alt="截图">` : ""}
          <span class="ocr-url">${escapeHtml(r.url || r.title || "")}</span>
        </div>
        <pre class="ocr-text">${escapeHtml(r.ocr_text)}</pre>
      </div>
    `).join("");
  } else {
    ocrResult.classList.add("hidden");
    ocrBody.innerHTML = "";
  }

  for (const row of state.rows) {
    const tr = document.createElement("tr");
    const screenshotCell = hasScreenshots
      ? `<td class="screenshot-cell">${row.screenshot ? `<img class="screenshot-thumb" src="data:image/png;base64,${row.screenshot}" onclick="showScreenshot(this.src)" alt="截图">` : ""}</td>`
      : "";
    tr.innerHTML = `
      <td title="${escapeHtml(row.text || "")}">${escapeHtml(row.text || "")}</td>
      <td><span class="tag">${escapeHtml(row.semantic_label || "")}</span></td>
      <td>${escapeHtml(String(row.semantic_confidence ?? ""))}</td>
      <td>${escapeHtml(row.sentiment || "")}</td>
      <td>${escapeHtml(row.emotion_vector_summary || "")}</td>
      <td>${escapeHtml(row.intent || "")}</td>
      <td>${escapeHtml(row.keywords || "")}</td>
      <td class="${row.needs_review === "是" ? "review" : ""}">${escapeHtml(row.needs_review || "")}</td>
      ${screenshotCell}
    `;
    tbody.appendChild(tr);
  }

  $("#resultMeta").textContent = `${state.rows.length} 条结果${saved?.csv ? `，已保存 ${saved.csv}` : ""}`;
  renderSummary(state.rows);
  toggleDownloads(true);
}

function renderFullText(data) {
  const lines = [];
  lines.push("========== 完整分析结果 ==========\n");

  if (data.task_type) lines.push(`任务类型：${data.task_type}`);
  if (data.sample_id) lines.push(`样本编号：${data.sample_id}`);
  if (data.analysis_source) lines.push(`分析来源：${data.analysis_source}`);
  if (data.overall_label) lines.push(`总体标签：${data.overall_label}`);
  if (data.severity) lines.push(`严重程度：${data.severity}`);
  if (data.summary) lines.push(`摘要：${data.summary}`);
  if (data.judgement_quality) lines.push(`Judgement 质量：${data.judgement_quality}`);
  if (data.overall_quality) lines.push(`总体质量：${data.overall_quality}`);
  if (data.translation_quality) lines.push(`翻译质量：${data.translation_quality}`);

  if (data.grammar_score != null) lines.push(`语法评分：${data.grammar_score}`);
  if (data.adequacy_score != null) lines.push(`充分性评分：${data.adequacy_score}`);
  if (data.fluency_score != null) lines.push(`流畅性评分：${data.fluency_score}`);

  if (data.categories && data.categories.length) {
    lines.push("\n--- 错误分类 ---");
    for (const cat of data.categories) {
      lines.push(`[${cat.status}] ${cat.category}（严重程度：${cat.severity}）`);
      if (cat.evidence && cat.evidence.length) {
        for (const e of cat.evidence) lines.push(`  证据：${e}`);
      }
      if (cat.suggestion) lines.push(`  建议：${cat.suggestion}`);
    }
  }

  if (data.dimensions && data.dimensions.length) {
    lines.push("\n--- 维度评价 ---");
    for (const d of data.dimensions) {
      lines.push(`[${d.status}] ${d.dimension}（评分：${d.score ?? ""}）`);
      if (d.evidence) {
        const ev = Array.isArray(d.evidence) ? d.evidence.join("；") : d.evidence;
        if (ev) lines.push(`  证据：${ev}`);
      }
      if (d.suggestion) lines.push(`  建议：${d.suggestion}`);
    }
  }

  if (data.error_items && data.error_items.length) {
    lines.push("\n--- 翻译错误 ---");
    for (const e of data.error_items) {
      lines.push(`[${e.error_type || e.type || "错误"}] ${e.source_segment || e.original || ""}`);
      lines.push(`  问题：${e.error || e.description || ""}`);
      lines.push(`  建议：${e.suggestion || e.fix || ""}`);
    }
  }

  if (data.response_objective_errors && data.response_objective_errors.length) {
    lines.push("\n--- 回复客观错误 ---");
    for (const e of data.response_objective_errors) {
      lines.push(`[${e.category}] ${e.error || ""}`);
      if (e.evidence) lines.push(`  证据：${Array.isArray(e.evidence) ? e.evidence.join("；") : e.evidence}`);
    }
  }
  if (data.judgement_missed_errors && data.judgement_missed_errors.length) {
    lines.push("\n--- Judgement 漏检错误 ---");
    for (const e of data.judgement_missed_errors) {
      lines.push(`[${e.category}] ${e.error || ""}`);
      if (e.evidence) lines.push(`  证据：${Array.isArray(e.evidence) ? e.evidence.join("；") : e.evidence}`);
    }
  }
  if (data.judgement_wrong_claims && data.judgement_wrong_claims.length) {
    lines.push("\n--- Judgement 错误断言 ---");
    for (const e of data.judgement_wrong_claims) {
      lines.push(`[${e.category}] ${e.error || ""}`);
      if (e.evidence) lines.push(`  证据：${Array.isArray(e.evidence) ? e.evidence.join("；") : e.evidence}`);
    }
  }
  if (data.judgement_extra_errors && data.judgement_extra_errors.length) {
    lines.push("\n--- Judgement 误判错误 ---");
    for (const e of data.judgement_extra_errors) {
      lines.push(`[${e.category}] ${e.error || ""}`);
      if (e.evidence) lines.push(`  证据：${Array.isArray(e.evidence) ? e.evidence.join("；") : e.evidence}`);
    }
  }

  if (data.final_explanation) lines.push(`\n结论：${data.final_explanation}`);

  if (data.local_api && data.local_api.used) {
    lines.push(`\n模型：${data.local_api.model || ""}（${data.local_api.base_url || ""}）`);
  }

  return `
    <details class="fulltext-box">
      <summary>查看完整分析文本</summary>
      <pre class="fulltext-content">${escapeHtml(lines.join("\n"))}</pre>
    </details>
  `;
}

function renderAudit(data) {
  renderAnnotationResults([{ ...data, task_type: "response_audit", row: data.row || data.rows?.[0] }], data.rows || [], data.saved);
  const report = $("#auditReport");
  report.classList.remove("hidden");
  const categories = data.categories || [];
  report.innerHTML = `
    <div class="audit-overview">
      <strong>${escapeHtml(data.overall_label || "")}</strong>
      <span>严重程度：${escapeHtml(data.severity || "")}</span>
      <p>${escapeHtml(data.summary || "")}</p>
    </div>
    <div class="audit-grid">
      ${categories.map(renderAuditCard).join("")}
    </div>
    ${renderFullText(data)}
  `;
}

function renderAnnotationResults(annotations, rows, saved) {
  state.annotations = annotations || [];
  const annotationRows = rows?.length ? rows : state.annotations.map((item) => item.row).filter(Boolean);
  renderResults(annotationRows, saved, { keepAnnotations: true });
  state.annotations = annotations || [];
  renderAnnotationCards();
}

function renderAnnotationCards() {
  const container = $("#annotationCards");
  if (!state.annotations.length) {
    container.classList.add("hidden");
    container.innerHTML = "";
    return;
  }

  container.classList.remove("hidden");
  container.innerHTML = state.annotations.map((item, index) => renderAnnotationCard(item, index)).join("");
}

function renderAnnotationCard(item, index) {
  const row = state.rows[index] || item.row || {};
  const taskType = item.task_type || row.task_type || "response_audit";
  const title = row.task_name || taskName(taskType);
  const sampleId = row.sample_id ? ` · ${escapeHtml(row.sample_id)}` : "";
  const finalValue = row.human_final || row.semantic_label || item.judgement_quality || item.overall_quality || item.translation_quality || "";
  return `
    <article class="annotation-card" data-index="${index}">
      <div class="annotation-head">
        <div>
          <h3>${escapeHtml(title)}${sampleId}</h3>
          <p>${escapeHtml(row.model_suggestion || item.final_explanation || row.summary || "")}</p>
        </div>
        <span class="tag">${escapeHtml(finalValue || "待标注")}</span>
      </div>
      ${renderTaskSpecificBody(item, row, taskType)}
      <div class="manual-review">
        <label>
          确认状态
          <select data-field="status" data-index="${index}">
            ${renderOptions(["待确认", "已确认", "需复核", "已修改"], row.status || "待确认")}
          </select>
        </label>
        <label>
          人工结论
          <select data-field="human_final" data-index="${index}">
            ${renderOptions(finalOptions(taskType), finalValue)}
          </select>
        </label>
        <label class="note-field">
          人工备注
          <textarea data-field="human_note" data-index="${index}" rows="3">${escapeHtml(row.human_note || "")}</textarea>
        </label>
      </div>
    </article>
  `;
}

function renderTaskSpecificBody(item, row, taskType) {
  if (taskType === "judgement_review") {
    const responseErrors = coerceList(item.response_objective_errors, row.response_objective_errors);
    const missed = coerceList(item.judgement_missed_errors, row.judgement_missed_errors);
    const wrong = coerceList(item.judgement_wrong_claims, row.judgement_wrong_claims);
    const extra = coerceList(item.judgement_extra_errors, row.judgement_extra_errors);
    return `
      <div class="annotation-section">
        <h4>回复真实客观错误</h4>
        ${renderEvidenceList(responseErrors, "未发现明确客观错误")}
      </div>
      <div class="annotation-grid">
        <div class="annotation-section">
          <h4>judgement 漏判</h4>
          ${renderEvidenceList(missed, "未发现漏判")}
        </div>
        <div class="annotation-section">
          <h4>错误分析/归因</h4>
          ${renderEvidenceList(wrong, "未发现错误分析")}
        </div>
        <div class="annotation-section">
          <h4>误判问题</h4>
          ${renderEvidenceList(extra, "未发现误判")}
        </div>
      </div>
    `;
  }

  if (taskType === "instruction_dimensions") {
    const dimensions = coerceList(item.dimensions, row.dimensions);
    return `<div class="dimension-grid">${dimensions.map(renderDimensionPill).join("")}</div>`;
  }

  if (taskType === "translation_grammar") {
    const errors = coerceList(item.error_items, row.error_items);
    return `
      <div class="score-row">
        <span>语法 ${escapeHtml(row.grammar_score ?? item.grammar_score ?? "")}</span>
        <span>忠实 ${escapeHtml(row.adequacy_score ?? item.adequacy_score ?? "")}</span>
        <span>流畅 ${escapeHtml(row.fluency_score ?? item.fluency_score ?? "")}</span>
      </div>
      <div class="annotation-section">
        <h4>错误清单</h4>
        ${renderEvidenceList(errors, "未发现错误")}
      </div>
    `;
  }

  const categories = item.categories || [];
  return `<div class="audit-grid compact-audit">${categories.map(renderAuditCard).join("")}</div>`;
}

function renderEvidenceList(items, emptyText) {
  if (!items.length) {
    return `<p class="muted">${escapeHtml(emptyText)}</p>`;
  }
  return `
    <ul class="evidence-list">
      ${items.map((item) => {
        const title = item.category || item.error_type || item.type || item.dimension || item.group || "证据";
        const body = item.error || item.claim || item.evidence || item.suggestion || item.correction || "";
        const detail = [item.evidence, item.correction, item.suggestion]
          .filter(Boolean)
          .filter((value, idx, arr) => arr.indexOf(value) === idx && value !== body)
          .join("；");
        return `<li><strong>${escapeHtml(title)}</strong><span>${escapeHtml(body)}</span>${detail ? `<em>${escapeHtml(detail)}</em>` : ""}</li>`;
      }).join("")}
    </ul>
  `;
}

function renderDimensionPill(item) {
  return `
    <div class="dimension-pill ${item.status === "存在问题" ? "issue" : ""}">
      <strong>${escapeHtml(item.dimension)}</strong>
      <span>${escapeHtml(item.status)} · ${escapeHtml(item.score ?? "")}</span>
      <p>${escapeHtml((item.evidence || []).join("；") || item.suggestion || "")}</p>
    </div>
  `;
}

function renderOptions(options, selected) {
  return options
    .map((option) => `<option value="${escapeHtml(option)}" ${option === selected ? "selected" : ""}>${escapeHtml(option)}</option>`)
    .join("");
}

function finalOptions(taskType) {
  if (taskType === "judgement_review") return ["不存在问题", "存在问题"];
  if (taskType === "instruction_dimensions") return ["合格", "需复核", "存在问题"];
  if (taskType === "translation_grammar") return ["合格", "存在错误", "需复核"];
  return ["基本合格", "存在问题"];
}

function finalNeedsReview(value) {
  return ["存在问题", "存在错误", "需复核"].includes(value);
}

function taskName(taskType) {
  return {
    response_audit: "回复质检",
    judgement_review: "Judgement复核",
    instruction_dimensions: "指令维度评价",
    translation_grammar: "中译英语法判定",
  }[taskType] || taskType;
}

function parseJsonList(value) {
  if (!value) return [];
  if (Array.isArray(value)) return value;
  try {
    const parsed = JSON.parse(value);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function coerceList(...values) {
  for (const value of values) {
    if (!value) continue;
    if (Array.isArray(value)) return value;
    if (typeof value === "string") {
      const parsed = parseJsonList(value);
      if (parsed.length || value.trim() === "[]") return parsed;
    } else if (typeof value === "object") {
      return [value];
    }
  }
  return [];
}

function renderJudgement(data) {
  renderResults(data.rows || [], data.saved);
  const report = $("#auditReport");
  report.classList.remove("hidden");
  const quality = data.judgement_quality || "未知";
  const missed = data.judgement_missed_errors || [];
  const wrong = data.judgement_wrong_claims || [];
  const extra = data.judgement_extra_errors || [];
  const responseErrors = data.response_objective_errors || [];
  const explanation = data.final_explanation || "";

  report.innerHTML = `
    <div class="audit-overview">
      <strong>Judgement 审查结果：${escapeHtml(quality)}</strong>
      <p>${escapeHtml(explanation)}</p>
    </div>
    <div class="audit-grid">
      ${responseErrors.map(renderErrorCard("回复客观错误")).join("")}
      ${missed.map(renderErrorCard("Judgement 漏检错误")).join("")}
      ${wrong.map(renderErrorCard("Judgement 错误断言")).join("")}
      ${extra.map(renderErrorCard("Judgement 误判错误")).join("")}
      ${responseErrors.length + missed.length + wrong.length + extra.length === 0
        ? '<article class="audit-card"><h3>未发现问题</h3><p>Judgement 复核未发现明显问题。</p></article>'
        : ""}
    </div>
    ${renderFullText(data)}
  `;
}

function renderErrorCard(title) {
  return (item) => `
    <article class="audit-card issue">
      <h3>${escapeHtml(title)}</h3>
      <p>类型：${escapeHtml(item.category || item.error_type || "")}</p>
      <p>错误：${escapeHtml(item.error || item.description || "")}</p>
      ${item.evidence ? `<p>证据：${escapeHtml(Array.isArray(item.evidence) ? item.evidence.join("；") : item.evidence)}</p>` : ""}
    </article>
  `;
}

function renderDimensions(data) {
  renderResults(data.rows || [], data.saved);
  const report = $("#auditReport");
  report.classList.remove("hidden");
  const quality = data.overall_quality || "未知";
  const dims = data.dimensions || [];
  const explanation = data.final_explanation || "";

  report.innerHTML = `
    <div class="audit-overview">
      <strong>指令维度评价：${escapeHtml(quality)}</strong>
      <p>${escapeHtml(explanation)}</p>
    </div>
    <div class="audit-grid">
      ${dims.map((d) => `
        <article class="audit-card ${d.status === "不合格" || d.status === "存在问题" ? "issue" : ""}">
          <h3>${escapeHtml(d.dimension)} · ${escapeHtml(d.status)}</h3>
          <p>评分：${escapeHtml(String(d.score ?? ""))}</p>
          <p>${escapeHtml(Array.isArray(d.evidence) ? d.evidence.join("；") : (d.evidence || ""))}</p>
          ${d.suggestion ? `<p>建议：${escapeHtml(d.suggestion)}</p>` : ""}
        </article>
      `).join("")}
      ${dims.length === 0
        ? '<article class="audit-card"><h3>无维度数据</h3><p>未获取到维度评价结果。</p></article>'
        : ""}
    </div>
    ${renderFullText(data)}
  `;
}

function renderTranslation(data) {
  renderResults(data.rows || [], data.saved);
  const report = $("#auditReport");
  report.classList.remove("hidden");
  const quality = data.translation_quality || "未知";
  const errors = data.error_items || [];
  const explanation = data.final_explanation || "";
  const grammarScore = data.grammar_score;
  const adequacyScore = data.adequacy_score;
  const fluencyScore = data.fluency_score;

  report.innerHTML = `
    <div class="audit-overview">
      <strong>翻译语法检查：${escapeHtml(quality)}</strong>
      <p>${escapeHtml(explanation)}</p>
      <div class="audit-scores">
        ${grammarScore != null ? `<span>语法：${escapeHtml(String(grammarScore))}</span>` : ""}
        ${adequacyScore != null ? `<span>充分性：${escapeHtml(String(adequacyScore))}</span>` : ""}
        ${fluencyScore != null ? `<span>流畅性：${escapeHtml(String(fluencyScore))}</span>` : ""}
      </div>
    </div>
    <div class="audit-grid">
      ${errors.map((e) => `
        <article class="audit-card issue">
          <h3>${escapeHtml(e.error_type || e.type || "语法错误")}</h3>
          <p>原文片段：${escapeHtml(e.source_segment || e.original || "")}</p>
          <p>问题：${escapeHtml(e.error || e.description || "")}</p>
          <p>建议：${escapeHtml(e.suggestion || e.fix || "")}</p>
        </article>
      `).join("")}
      ${errors.length === 0
        ? '<article class="audit-card"><h3>未发现问题</h3><p>翻译语法检查未发现明显错误。</p></article>'
        : ""}
    </div>
    ${renderFullText(data)}
  `;
}

function renderAuditCard(item) {
  const issue = item.status === "存在";
  const evidence = (item.evidence || []).length ? item.evidence.join("；") : item.suggestion || "";
  return `
    <article class="audit-card ${issue ? "issue" : ""}">
      <h3>${escapeHtml(item.category)} · ${escapeHtml(item.status)}</h3>
      <p>严重程度：${escapeHtml(item.severity)}</p>
      <p>${escapeHtml(evidence)}</p>
    </article>
  `;
}

function showScreenshot(src) {
  const modal = $("#screenshotModal");
  const img = $("#screenshotModalImg");
  img.src = src;
  modal.style.display = "";
  modal.classList.remove("hidden");
  modal.onclick = (e) => {
    if (e.target === modal) {
      modal.classList.add("hidden");
    }
  };
}

function renderSummary(rows) {
  const reviewCount = rows.filter((row) => row.needs_review === "是").length;
  const labels = countBy(rows, "semantic_label");
  const sentiments = countBy(rows, "sentiment");
  const topLabel = topEntry(labels);
  const topSentiment = topEntry(sentiments);

  $("#summary").innerHTML = `
    <div class="metric"><strong>${rows.length}</strong><span>总量</span></div>
    <div class="metric"><strong>${reviewCount}</strong><span>需复核</span></div>
    <div class="metric"><strong>${escapeHtml(topLabel)}</strong><span>主要标签</span></div>
    <div class="metric"><strong>${escapeHtml(topSentiment)}</strong><span>主要情感</span></div>
  `;
}

function renderAutomationEvents(events) {
  if (!events.length) return;
  $("#auditReport").classList.remove("hidden");
  $("#auditReport").innerHTML = `
    <div class="audit-overview">
      <strong>自动化执行记录</strong>
      <span>${events.length} 条</span>
      <p>${escapeHtml(events.map((item) => `${item.sample_id || "-"}:${item.status}`).join(" / "))}</p>
    </div>
  `;
}

function renderWebAutoFlowReport(data) {
  const page = data.page || {};
  const detection = data.detection || {};
  const sample = detection.sample || {};
  const firstRow = (data.rows || [])[0] || {};
  const fields = Object.entries(sample)
    .filter(([, value]) => String(value || "").trim())
    .map(([key, value]) => `${key}: ${String(value).length}字`);
  const events = (data.events || []).map((item) => `${item.status}: ${item.message || item.task_type || ""}`);
  const finalText = buildWebAutoFlowFinalText(data, firstRow);
  const flowHtml = `
    <div class="audit-overview">
      <strong>网页全流程结果</strong>
      <span>${escapeHtml(data.task_type || "unknown")}</span>
      <p>页面：${escapeHtml(page.title || page.url || "-")}</p>
      <p>置信度：${escapeHtml(detection.confidence ?? "-")}；字段：${escapeHtml(fields.join(" / ") || "未抽取到结构化字段")}</p>
      <p>${escapeHtml(detection.final_explanation || events.join(" / ") || "流程已完成")}</p>
    </div>
  `;
  $("#auditReport").classList.remove("hidden");
  $("#auditReport").innerHTML = flowHtml;

  const inline = $("#automationFlowReport");
  if (inline) {
    inline.classList.remove("hidden");
    inline.innerHTML = `
      <div class="flow-head">
        <div>
          <h3>后台运行流程</h3>
          <p>${escapeHtml(page.title || page.url || "-")}</p>
        </div>
        <span class="tag">${escapeHtml(data.task_type || "unknown")}</span>
      </div>
      ${page.screenshot_b64 ? `
        <button class="screenshot-preview-button" type="button" onclick="showScreenshot('data:image/png;base64,${page.screenshot_b64}')">
          <img src="data:image/png;base64,${page.screenshot_b64}" alt="网页截图预览">
          <span>查看网页截图</span>
        </button>
      ` : ""}
      <ul class="flow-steps">
        ${(data.events || []).map((item) => `
          <li>
            <span class="flow-status">${escapeHtml(item.status || "-")}</span>
            <span class="flow-message">${escapeHtml(item.message || item.task_type || "")}</span>
          </li>
        `).join("")}
      </ul>
      <div class="flow-result">${escapeHtml(finalText)}</div>
    `;
  }
}

function buildWebAutoFlowFinalText(data, row) {
  if (row.human_final) return `最终结论：${row.human_final}`;
  const parts = [];
  if (row.semantic_label) parts.push(`语义标签：${row.semantic_label}`);
  if (row.sentiment) parts.push(`情感：${row.sentiment}`);
  if (row.intent) parts.push(`意图：${row.intent}`);
  if (row.keywords) parts.push(`关键词：${row.keywords}`);
  if (parts.length) return parts.join("；");
  const detection = data.detection || {};
  return detection.final_explanation || "流程已完成，但没有生成可展示的结果。";
}

function countBy(rows, key) {
  return rows.reduce((acc, row) => {
    const value = row[key] || "未分类";
    acc[value] = (acc[value] || 0) + 1;
    return acc;
  }, {});
}

function topEntry(counts) {
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  return entries.length ? entries[0][0] : "-";
}

function toggleDownloads(enabled) {
  $("#downloadCsv").disabled = !enabled;
  $("#downloadJsonl").disabled = !enabled;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function parseCsv(text) {
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;

  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    const next = text[index + 1];

    if (quoted) {
      if (char === '"' && next === '"') {
        cell += '"';
        index += 1;
      } else if (char === '"') {
        quoted = false;
      } else {
        cell += char;
      }
      continue;
    }

    if (char === '"') {
      quoted = true;
    } else if (char === ",") {
      row.push(cell);
      cell = "";
    } else if (char === "\n") {
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else if (char !== "\r") {
      cell += char;
    }
  }

  row.push(cell);
  if (row.some((item) => item !== "")) {
    rows.push(row);
  }

  const headers = rows.shift() || [];
  const objects = rows.map((items) => {
    const object = {};
    headers.forEach((header, index) => {
      object[header] = items[index] || "";
    });
    return object;
  });
  return { headers, rows: objects };
}

function toCsv(rows) {
  if (!rows.length) return "";
  const headers = Array.from(rows.reduce((set, row) => {
    Object.keys(row).forEach((key) => set.add(key));
    return set;
  }, new Set()));
  return [
    headers.join(","),
    ...rows.map((row) => headers.map((header) => csvCell(row[header])).join(",")),
  ].join("\n");
}

function csvCell(value) {
  const text = String(value ?? "");
  if (/[",\n\r]/.test(text)) {
    return `"${text.replaceAll('"', '""')}"`;
  }
  return text;
}

function download(filename, content, type) {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

$("#runText").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    setBusy(button, true);
    const data = await api("/api/analyze-text", { text: $("#textInput").value });
    renderResults(data.rows, data.saved);
    showToast("文本分析完成");
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#clearText").addEventListener("click", () => {
  $("#textInput").value = "";
});

$("#csvFile").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  const text = await file.text();
  const parsed = parseCsv(text.replace(/^\uFEFF/, ""));
  state.csvRows = parsed.rows;
  state.csvHeaders = parsed.headers;

  $("#textColumn").innerHTML = parsed.headers
    .map((header) => `<option value="${escapeHtml(header)}">${escapeHtml(header)}</option>`)
    .join("");
  if (parsed.headers.includes("text")) {
    $("#textColumn").value = "text";
  }
  $("#csvPreview").textContent = `${file.name} · ${parsed.rows.length} 行 · ${parsed.headers.join(" / ")}`;
});

$("#runCsv").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    if (!state.csvRows.length) {
      throw new Error("请选择 CSV 文件");
    }
    setBusy(button, true);
    const data = await api("/api/analyze-rows", {
      rows: state.csvRows,
      text_column: $("#textColumn").value,
      task_type: $("#csvTaskType").value,
      use_local_api: $("#useLocalApiCsv").checked,
    });
    if (data.annotations?.length) {
      renderAnnotationResults(data.annotations, data.rows, data.saved);
    } else {
      renderResults(data.rows, data.saved);
    }
    showToast("CSV 分析完成");
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#runCrawl").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    setBusy(button, true);
    const data = await api("/api/crawl", {
      urls: $("#urlInput").value,
      max_pages: $("#maxPages").value,
      wait: $("#waitSeconds").value,
      delay: $("#delaySeconds").value,
      browser_channel: $("#browserChannel").value,
      follow_links: $("#followLinks").checked,
      allow_cross_domain: $("#allowCrossDomain").checked,
      headful: $("#headful").checked,
      screenshot: $("#doScreenshot").checked,
      auto_scroll: $("#autoScroll").checked,
      scroll_times: $("#scrollTimes").value,
      scroll_wait: $("#scrollWait").value,
      click_selectors: $("#clickSelectors").value,
      wait_selector: $("#waitSelector").value,
      wait_until: $("#waitUntil").value,
    });
    renderResults(data.rows, data.saved);
    showToast("网页分析完成");
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#runAudit").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    setBusy(button, true);
    const data = await api("/api/evaluate-response", {
      instruction: $("#auditInstruction").value,
      response: $("#auditResponse").value,
      use_local_api: $("#useLocalApiAudit").checked,
    });
    renderAudit(data);
    showToast("质检分类完成");
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#runJudgement").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    setBusy(button, true);
    const data = await api("/api/evaluate-judgement", {
      instruction: $("#judgementInstruction").value,
      response: $("#judgementResponse").value,
      judgement: $("#judgementText").value,
      use_local_api: $("#useLocalApiJudgement").checked,
    });
    renderAnnotationResults(data.annotations || [data], data.rows, data.saved);
    showToast("Judgement 复核完成");
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#runDimensions").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    setBusy(button, true);
    const data = await api("/api/evaluate-instruction-dimensions", {
      instruction: $("#dimensionInstruction").value,
      use_local_api: $("#useLocalApiDimensions").checked,
    });
    renderAnnotationResults(data.annotations || [data], data.rows, data.saved);
    showToast("指令维度评价完成");
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#runTranslation").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    setBusy(button, true);
    const data = await api("/api/evaluate-translation", {
      source_text: $("#sourceText").value,
      translated_text: $("#translatedText").value,
      use_local_api: $("#useLocalApiTranslation").checked,
    });
    renderAnnotationResults(data.annotations || [data], data.rows, data.saved);
    showToast("翻译语法检查完成");
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#runAutomation").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    setBusy(button, true);
    const data = await api("/api/automation-run", readAutomationForm());
    renderAnnotationResults(data.annotations || [], data.rows || [], data.saved);
    renderAutomationEvents(data.events || []);
    showToast("自动化流程完成");
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#discoverAutomation").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    setBusy(button, true);
    const data = await api("/api/automation-discover", readAutomationForm());
    applyAutomationDiscovery(data);
    showToast("页面字段识别完成");
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#runWebAutoFlow").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const inline = $("#automationFlowReport");
  try {
    setBusy(button, true);
    if (inline) {
      inline.classList.remove("hidden");
      inline.innerHTML = `
        <div class="flow-head">
          <div>
            <h3>后台运行流程</h3>
            <p>正在启动 Playwright 抓取页面文本...</p>
          </div>
          <span class="tag">running</span>
        </div>
        <ul class="flow-steps">
          <li><span class="flow-status">started</span><span class="flow-message">已提交请求，等待网页抓取、任务识别和分析结果。</span></li>
        </ul>
      `;
    }
    const data = await api("/api/web-auto-flow", readAutomationForm());
    renderAnnotationResults(data.annotations || [], data.rows || [], data.saved);
    renderWebAutoFlowReport(data);
    showToast("网页全流程完成");
  } catch (error) {
    if (inline) {
      inline.classList.remove("hidden");
      inline.innerHTML = `
        <div class="flow-head">
          <div>
            <h3>后台运行流程</h3>
            <p>运行失败</p>
          </div>
          <span class="tag">error</span>
        </div>
        <div class="flow-result">${escapeHtml(error.message)}</div>
      `;
    }
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#annotationCards").addEventListener("change", (event) => {
  const target = event.target;
  const index = Number(target.dataset.index);
  const field = target.dataset.field;
  if (!Number.isInteger(index) || !field || !state.rows[index]) return;
  state.rows[index][field] = target.value;
  if (field === "human_final") {
    state.rows[index].semantic_label = target.value;
    state.rows[index].needs_review = finalNeedsReview(target.value) ? "是" : "否";
    const card = target.closest(".annotation-card");
    const tag = card?.querySelector(".annotation-head .tag");
    if (tag) tag.textContent = target.value;
    const tableRow = $("#resultRows").querySelectorAll("tr")[index];
    const reviewCell = tableRow?.querySelectorAll("td")[7];
    if (reviewCell) {
      reviewCell.textContent = state.rows[index].needs_review;
      reviewCell.classList.toggle("review", state.rows[index].needs_review === "是");
    }
  }
});

$("#annotationCards").addEventListener("input", (event) => {
  const target = event.target;
  const index = Number(target.dataset.index);
  const field = target.dataset.field;
  if (!Number.isInteger(index) || !field || !state.rows[index]) return;
  state.rows[index][field] = target.value;
});

$("#saveLocalApi").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    setBusy(button, true);
    const data = await api("/api/local-api", readLocalApiForm());
    state.localApi = data.config;
    fillLocalApiForm(data.config);
    $("#localApiKey").value = "";
    showToast("本地 API 配置已保存");
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#testLocalApi").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    setBusy(button, true);
    $("#localApiStatus").textContent = "测试中...";
    const data = await api("/api/local-api/test", readLocalApiForm());
    $("#localApiStatus").textContent = `测试通过：${data.model} · ${data.preview}`;
    showToast("本地 API 测试通过");
  } catch (error) {
    $("#localApiStatus").textContent = `测试失败：${error.message}`;
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

$("#apiProvider").addEventListener("change", (event) => {
  applyApiPreset(event.target.value);
});

$("#guidelineTask").addEventListener("change", (event) => {
  fillGuidelineEditor(event.target.value);
});

$("#applyGuidelinePrompt").addEventListener("click", () => {
  $("#localApiSystemPrompt").value = buildSmartSystemPrompt($("#guidelineTask").value);
  showToast("已应用到系统提示词，记得保存模型 API 配置");
});

$("#saveLabels").addEventListener("click", async () => {
  try {
    const labels = JSON.parse($("#labelsEditor").value);
    const data = await api("/api/labels", { labels });
    state.labels = data.labels;
    $("#labelsEditor").value = JSON.stringify(state.labels, null, 2);
    showToast("标签已保存");
  } catch (error) {
    showToast(error.message);
  }
});

$("#refreshLabels").addEventListener("click", loadHealth);

$("#downloadCsv").addEventListener("click", () => {
  download("analysis-results.csv", "\uFEFF" + toCsv(state.rows), "text/csv;charset=utf-8");
});

$("#downloadJsonl").addEventListener("click", () => {
  const content = state.rows.map((row) => JSON.stringify(row)).join("\n");
  download("analysis-results.jsonl", content, "application/jsonl;charset=utf-8");
});

$$(".tab").forEach((tab) => {
  tab.addEventListener("click", () => activateTab(tab.dataset.tab));
});

$("#autoScroll").addEventListener("change", (event) => {
  $("#autoScrollOptions").style.display = event.target.checked ? "" : "none";
});

// 图片上传功能
let uploadedImageBase64 = "";

$("#imageUploadArea").addEventListener("click", () => {
  $("#imageFileInput").click();
});

$("#imageUploadArea").addEventListener("dragover", (e) => {
  e.preventDefault();
  $("#imageUploadArea").classList.add("dragover");
});

$("#imageUploadArea").addEventListener("dragleave", () => {
  $("#imageUploadArea").classList.remove("dragover");
});

$("#imageUploadArea").addEventListener("drop", (e) => {
  e.preventDefault();
  $("#imageUploadArea").classList.remove("dragover");
  const file = e.dataTransfer.files[0];
  if (file && file.type.startsWith("image/")) {
    handleImageFile(file);
  }
});

$("#imageFileInput").addEventListener("change", (e) => {
  const file = e.target.files[0];
  if (file) {
    handleImageFile(file);
  }
});

function handleImageFile(file) {
  const reader = new FileReader();
  reader.onload = (e) => {
    uploadedImageBase64 = e.target.result;
    $("#imagePreview").src = uploadedImageBase64;
    $("#imagePreview").classList.remove("hidden");
    $("#imageUploadPlaceholder").style.display = "none";
  };
  reader.readAsDataURL(file);
}

$("#runImage").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  try {
    if (!uploadedImageBase64) {
      throw new Error("请先上传图片");
    }
    setBusy(button, true);
    const data = await api("/api/analyze-image", {
      image: uploadedImageBase64,
      instruction: $("#imageInstruction").value,
    });

    // 显示识别文本
    const ocrResult = $("#imageOcrResult");
    const ocrBody = $("#imageOcrBody");
    if (data.ocr_text) {
      ocrResult.classList.remove("hidden");
      ocrBody.innerHTML = `<pre class="ocr-text">${escapeHtml(data.ocr_text)}</pre>`;
    } else {
      ocrResult.classList.add("hidden");
    }

    // 显示分析结果
    if (data.rows && data.rows.length) {
      renderResults(data.rows, null);
    }
    showToast("图片分析完成");
  } catch (error) {
    showToast(error.message);
  } finally {
    setBusy(button, false);
  }
});

// 页面加载时强制隐藏截图弹窗
const screenshotModal = document.getElementById("screenshotModal");
if (screenshotModal) {
  screenshotModal.classList.add("hidden");
}

loadHealth();
