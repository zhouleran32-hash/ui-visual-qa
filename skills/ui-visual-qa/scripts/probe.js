/**
 * ui-visual-qa read-only browser probe (schema_version: 1).
 *
 * Collects DOM geometry, computed styles, text line rects, clip bounds,
 * normalized sRGB color stacks, hit-test occlusion, fixed/sticky coverage,
 * image health, and coarse vertical layout coverage without clicking or typing.
 */
(options) => {
  const opts = options || {};
  const maxElements = Number.isFinite(opts.maxElements) ? opts.maxElements : 6000;
  const maxFrames = Number.isFinite(opts.maxFrames) ? opts.maxFrames : 10;
  const maxFrameDepth = Number.isFinite(opts.maxFrameDepth) ? opts.maxFrameDepth : 3;
  const maxHitTests = 250;
  const maxLineRects = 20;

  // Offscreen 1x1 canvas used to normalize exotic CSS colors (oklch, lab, color(), names)
  // into standard sRGB rgba(...) strings that pure Python can parse deterministically.
  const colorCanvas = document.createElement("canvas");
  colorCanvas.width = 1;
  colorCanvas.height = 1;
  const colorCtx = colorCanvas.getContext("2d", { willReadFrequently: true });
  const colorCache = new Map();

  function normalizeColor(rawColor) {
    if (!rawColor || typeof rawColor !== "string") {
      return "rgba(0, 0, 0, 0)";
    }
    const trimmed = rawColor.trim();
    if (colorCache.has(trimmed)) {
      return colorCache.get(trimmed);
    }
    // Chromium already returns rgb(...) or rgba(...) for most standard sRGB values.
    if (/^rgba?\(\s*[\d.]+\s*,\s*[\d.]+\s*,\s*[\d.]+(\s*,\s*[\d.]+)?\s*\)$/i.test(trimmed)) {
      colorCache.set(trimmed, trimmed);
      return trimmed;
    }
    if (trimmed === "transparent") {
      colorCache.set(trimmed, "rgba(0, 0, 0, 0)");
      return "rgba(0, 0, 0, 0)";
    }
    let out = "rgba(0, 0, 0, 0)";
    if (colorCtx) {
      try {
        colorCtx.clearRect(0, 0, 1, 1);
        colorCtx.fillStyle = "rgba(0, 0, 0, 0)";
        colorCtx.fillStyle = trimmed;
        colorCtx.fillRect(0, 0, 1, 1);
        const data = colorCtx.getImageData(0, 0, 1, 1).data;
        const alpha = +(data[3] / 255).toFixed(4);
        out = `rgba(${data[0]}, ${data[1]}, ${data[2]}, ${alpha})`;
      } catch (_err) {
        out = "rgba(0, 0, 0, 0)";
      }
    }
    colorCache.set(trimmed, out);
    return out;
  }

  function parseAlphaFromNormalized(normStr) {
    if (!normStr) return 0;
    const m = normStr.match(/^rgba\([^,]+,[^,]+,[^,]+,\s*([\d.]+)\s*\)$/i);
    if (m) return parseFloat(m[1]);
    if (/^rgb\(/i.test(normStr)) return 1;
    return 0;
  }

  function parsePx(val) {
    if (!val || val === "normal" || val === "auto" || val === "none") return 0;
    const n = parseFloat(val);
    return Number.isFinite(n) ? n : 0;
  }

  function cssEscapeIdent(str) {
    if (typeof CSS !== "undefined" && typeof CSS.escape === "function") {
      return CSS.escape(str);
    }
    return String(str).replace(/[^a-zA-Z0-9_-]/g, (ch) => "\\" + ch);
  }

  const BLOCK_TAGS = new Set([
    "p", "div", "li", "blockquote", "td", "th", "dd", "dt",
    "h1", "h2", "h3", "h4", "h5", "h6", "article", "section",
    "figcaption", "main", "aside", "header", "footer", "nav", "pre"
  ]);

  // Merge consecutive line rects that share nearly the same vertical Y band to count visual lines accurately.
  function countVisualLines(rects) {
    if (!rects.length) return 0;
    const ys = rects.map((r) => r.y).sort((a, b) => a - b);
    let lines = 1;
    let lastY = ys[0];
    for (let k = 1; k < ys.length; k++) {
      if (ys[k] - lastY > 3) {
        lines++;
        lastY = ys[k];
      }
    }
    return lines;
  }

  function cleanText(str, maxLen = 60) {
    if (!str) return "";
    const collapsed = str.replace(/\s+/g, " ").trim();
    if (collapsed.length <= maxLen) return collapsed;
    return collapsed.slice(0, maxLen);
  }

  function intersectRects(a, b) {
    if (!a) return b;
    if (!b) return a;
    const x1 = Math.max(a.x, b.x);
    const y1 = Math.max(a.y, b.y);
    const x2 = Math.min(a.x + a.width, b.x + b.width);
    const y2 = Math.min(a.y + a.height, b.y + b.height);
    return {
      x: x1,
      y: y1,
      width: Math.max(0, x2 - x1),
      height: Math.max(0, y2 - y1),
    };
  }

  function rectFromDomRect(r, sx, sy) {
    return {
      x: +(r.left + sx).toFixed(2),
      y: +(r.top + sy).toFixed(2),
      width: +r.width.toFixed(2),
      height: +r.height.toFixed(2),
    };
  }

  function isScreenReaderOnly(el, style, rect, docEl, win) {
    const clip = style.clip || "";
    const clipPath = style.clipPath || "";
    if (clip === "rect(0px, 0px, 0px, 0px)" || clip === "rect(1px, 1px, 1px, 1px)") {
      return true;
    }
    if (clipPath.includes("inset(50%)") || clipPath.includes("inset(100%)")) {
      return true;
    }
    if (
      (rect.width <= 2 && rect.height <= 2) &&
      (style.overflow === "hidden" || style.overflowX === "hidden" || style.overflowY === "hidden")
    ) {
      return true;
    }
    if (style.position === "absolute" || style.position === "fixed") {
      if (rect.x + rect.width <= 0 || rect.y + rect.height <= 0) {
        return true;
      }
      if (rect.x > (docEl.clientWidth || win.innerWidth) + 2000) {
        return true;
      }
    }
    return false;
  }

  function isInteractiveElement(el, style) {
    const tag = el.tagName.toLowerCase();
    if (tag === "a" && el.hasAttribute("href")) return true;
    if (tag === "button" || tag === "select" || tag === "textarea" || tag === "summary") return true;
    if (tag === "input" && (el.getAttribute("type") || "").toLowerCase() !== "hidden") return true;
    const role = (el.getAttribute("role") || "").toLowerCase();
    if (["button", "link", "checkbox", "radio", "switch", "tab", "menuitem", "combobox", "slider"].includes(role)) {
      return true;
    }
    const tabIdx = el.getAttribute("tabindex");
    if (tabIdx !== null && tabIdx !== "-1") return true;
    if (style && style.cursor === "pointer" && (tag === "div" || tag === "span" || tag === "li")) {
      return true;
    }
    return false;
  }

  function logicalParent(node) {
    if (!node) return null;
    return node.parentElement || (node.parentNode && node.parentNode.host ? node.parentNode.host : null);
  }

  // Check if an inline interactive element sits inside running prose text (WCAG 2.5.8 Inline exception).
  function isInlineInRunningText(el, style, body, docEl, styleOf) {
    if (style.display !== "inline") return false;
    const tagSelf = el.tagName.toLowerCase();
    if (["button", "input", "select", "textarea"].includes(tagSelf)) return false;
    let cur = logicalParent(el);
    while (cur && cur !== body && cur !== docEl) {
      const cStyle = styleOf(cur);
      const tag = cur.tagName.toLowerCase();
      if (
        cStyle.display === "block" ||
        cStyle.display === "list-item" ||
        tag === "p" ||
        tag === "li" ||
        tag === "td" ||
        tag === "th" ||
        tag === "dd" ||
        tag === "blockquote" ||
        tag === "figcaption"
      ) {
        const totalText = cleanText(cur.textContent || "", 500);
        const ownText = cleanText(el.textContent || "", 500);
        return totalText.length > ownText.length + 12;
      }
      cur = logicalParent(cur);
    }
    return false;
  }

  function isRelatedToInteractive(target, topmost) {
    if (!topmost) return false;
    if (topmost === target) return true;
    if (target.contains(topmost) || topmost.contains(target)) return true;
    if (topmost.assignedSlot && target.contains(topmost.assignedSlot)) return true;
    const tRoot = target.getRootNode ? target.getRootNode() : null;
    if (tRoot && tRoot.host === topmost && target.querySelector && target.querySelector("slot")) return true;
    let walker = logicalParent(topmost);
    while (walker) {
      if (walker === target) return true;
      walker = logicalParent(walker);
    }
    // Associated <label> element (either via htmlFor or .labels) is allowed to receive click hits.
    if (target.labels) {
      for (const lbl of target.labels) {
        if (lbl === topmost || lbl.contains(topmost)) return true;
      }
    }
    const lblAncestor = topmost.closest ? topmost.closest("label") : null;
    if (lblAncestor) {
      if (lblAncestor.control === target) return true;
      const htmlFor = lblAncestor.getAttribute("for");
      if (htmlFor && target.id && htmlFor === target.id) return true;
    }
    return false;
  }

  function probeDocument(win, doc, depth, budget, inheritedBgLayers) {
    const docEl = doc && doc.documentElement;
    const body = doc && doc.body;
    if (!win || !doc || !docEl) return null;

    const styleOf = (node) => win.getComputedStyle(node);
    const origScrollX = win.scrollX || win.pageXOffset || 0;
    const origScrollY = win.scrollY || win.pageYOffset || 0;
    const sx = origScrollX;
    const sy = origScrollY;

    // Generate a unique, readable CSS selector up to 4 levels deep (piercing open Shadow DOM with ::shadow).
    const selectorCache = new WeakMap();
    function buildUniqueSelector(el) {
      if (!el || el.nodeType !== 1) return "";
      if (selectorCache.has(el)) return selectorCache.get(el);

      const rootNode = el.getRootNode ? el.getRootNode() : doc;
      const isShadowChild = Boolean(rootNode && rootNode !== doc && rootNode.host);
      const queryScope = isShadowChild ? rootNode : doc;
      const boundary = isShadowChild ? rootNode : docEl;

      if (!isShadowChild) {
        if (el === docEl) {
          selectorCache.set(el, "html");
          return "html";
        }
        if (el === body) {
          selectorCache.set(el, "body");
          return "body";
        }
      }

      if (el.id) {
        const idSel = "#" + cssEscapeIdent(el.id);
        try {
          if (queryScope.querySelectorAll(idSel).length === 1) {
            const full = isShadowChild ? `${buildUniqueSelector(rootNode.host)} ::shadow ${idSel}` : idSel;
            selectorCache.set(el, full);
            return full;
          }
        } catch (_e) {
          // Fall through to path selector
        }
      }

      const parts = [];
      let cur = el;
      let hop = 0;
      while (cur && cur.nodeType === 1 && cur !== boundary && hop < 4) {
        if (cur.id && hop > 0) {
          const idSel = "#" + cssEscapeIdent(cur.id);
          try {
            if (queryScope.querySelectorAll(idSel).length === 1) {
              parts.unshift(idSel);
              break;
            }
          } catch (_e) {
            // Ignore malformed ID
          }
        }

        const tag = cur.tagName.toLowerCase();
        let part = tag;
        if (cur.classList && cur.classList.length > 0) {
          const classes = Array.from(cur.classList)
            .filter((c) => c && !c.startsWith("uiqa-"))
            .slice(0, 2)
            .map((c) => "." + cssEscapeIdent(c));
          part += classes.join("");
        }

        const parent = cur.parentElement;
        if (parent && (isShadowChild || cur !== body)) {
          let sameTagCount = 0;
          let nthIndex = 0;
          for (const sib of parent.children) {
            if (sib.tagName === cur.tagName) {
              sameTagCount++;
              if (sib === cur) nthIndex = sameTagCount;
            }
          }
          if (sameTagCount > 1) {
            part += `:nth-of-type(${nthIndex})`;
          }
        }

        parts.unshift(part);
        const candidate = parts.join(" > ");
        try {
          if (queryScope.querySelectorAll(candidate).length === 1) {
            const full = isShadowChild ? `${buildUniqueSelector(rootNode.host)} ::shadow ${candidate}` : candidate;
            selectorCache.set(el, full);
            return full;
          }
        } catch (_e) {
          // Continue climbing
        }
        cur = cur.parentElement;
        hop++;
      }

      const localSel = parts.join(" > ");
      const finalSel = isShadowChild ? `${buildUniqueSelector(rootNode.host)} ::shadow ${localSel}` : localSel;
      selectorCache.set(el, finalSel);
      return finalSel;
    }

    function computeHasAccessibleName(el, tag, role, typeAttr) {
      const needsName =
        tag === "button" ||
        (tag === "a" && el.hasAttribute("href")) ||
        role === "button" ||
        role === "link" ||
        (tag === "input" && ["button", "submit", "reset", "image"].includes(typeAttr));
      if (!needsName) return null;

      if ((el.getAttribute("aria-label") || "").trim()) return true;
      if ((el.getAttribute("title") || "").trim()) return true;

      const labelledBy = (el.getAttribute("aria-labelledby") || "").trim();
      if (labelledBy) {
        const rootNode = el.getRootNode ? el.getRootNode() : doc;
        for (const refId of labelledBy.split(/\s+/)) {
          const refEl =
            (rootNode && typeof rootNode.getElementById === "function" ? rootNode.getElementById(refId) : null) ||
            doc.getElementById(refId);
          if (refEl && (refEl.textContent || "").trim()) return true;
        }
      }

      if (tag === "input") {
        if (typeAttr === "image" && (el.getAttribute("alt") || "").trim()) return true;
        if (["button", "submit", "reset"].includes(typeAttr) && (el.getAttribute("value") || el.value || "").trim()) {
          return true;
        }
        if ((typeAttr === "submit" || typeAttr === "reset") && !el.hasAttribute("value")) return true;
        return false;
      }

      if (cleanText(el.textContent || "", 200)) return true;

      for (const img of el.querySelectorAll("img")) {
        if ((img.getAttribute("alt") || "").trim()) return true;
      }
      for (const svg of el.querySelectorAll("svg")) {
        if ((svg.getAttribute("aria-hidden") || "").toLowerCase() === "true") continue;
        if ((svg.getAttribute("aria-label") || "").trim()) return true;
        const tEl = svg.querySelector("title");
        if (tEl && (tEl.textContent || "").trim()) return true;
      }
      for (const slot of el.querySelectorAll("slot")) {
        if (typeof slot.assignedNodes !== "function") continue;
        for (const assigned of slot.assignedNodes({ flatten: true })) {
          if (assigned.nodeType === 3 && (assigned.nodeValue || "").trim()) return true;
          if (assigned.nodeType === 1) {
            if ((assigned.textContent || "").trim()) return true;
            if (assigned.tagName.toLowerCase() === "img" && (assigned.getAttribute("alt") || "").trim()) return true;
          }
        }
      }
      return false;
    }

    function deepElementFromPoint(x, y) {
      let top = doc.elementFromPoint(x, y);
      let hops = 0;
      while (top && top.shadowRoot && typeof top.shadowRoot.elementFromPoint === "function" && hops < 6) {
        const inner = top.shadowRoot.elementFromPoint(x, y);
        if (!inner || inner === top) break;
        top = inner;
        hops++;
      }
      return top;
    }

    const elements = [];
    const domList = [];
    const elToIndex = new Map();
    let truncated = false;
    let totalSeen = 0;

    // Walk light DOM and open Shadow DOM in pre-order so parent_index is always defined before child_index.
    const stack = [docEl];
    const rawNodes = [];
    while (stack.length > 0) {
      const node = stack.pop();
      totalSeen++;
      if (budget.remaining > 0) {
        const idx = rawNodes.length;
        elToIndex.set(node, idx);
        rawNodes.push(node);
        budget.remaining--;
      } else {
        truncated = true;
      }
      const children = node.children;
      for (let i = children.length - 1; i >= 0; i--) {
        stack.push(children[i]);
      }
      if (node.shadowRoot && node.shadowRoot.children) {
        const sChildren = node.shadowRoot.children;
        for (let i = sChildren.length - 1; i >= 0; i--) {
          stack.push(sChildren[i]);
        }
      }
    }

    // First pass: collect styles and document rects for every kept node.
    const styleByIdx = new Array(rawNodes.length);
    const rectByIdx = new Array(rawNodes.length);
    const effOpacityByIdx = new Array(rawNodes.length);
    const srOnlyByIdx = new Array(rawNodes.length);
    const visibleByIdx = new Array(rawNodes.length);
    const clipRectByIdx = new Array(rawNodes.length);
    const scrollClipRectByIdx = new Array(rawNodes.length);
    const hasScrollXAncestorByIdx = new Array(rawNodes.length);

    for (let i = 0; i < rawNodes.length; i++) {
      const el = rawNodes[i];
      const parentEl = logicalParent(el);
      const parentIdx = parentEl && elToIndex.has(parentEl) ? elToIndex.get(parentEl) : null;
      const style = styleOf(el);
      styleByIdx[i] = style;

      const domRect = el.getBoundingClientRect();
      const docRect = rectFromDomRect(domRect, sx, sy);
      rectByIdx[i] = docRect;

      const selfOpacity = parseFloat(style.opacity);
      const op = Number.isFinite(selfOpacity) ? selfOpacity : 1.0;
      const parentOp = parentIdx !== null ? effOpacityByIdx[parentIdx] : 1.0;
      effOpacityByIdx[i] = +(op * parentOp).toFixed(4);

      const srOnly = isScreenReaderOnly(el, style, docRect, docEl, win);
      srOnlyByIdx[i] = srOnly;

    const parentVisible = parentIdx !== null ? visibleByIdx[parentIdx] : true;
    const isHiddenStyle =
      style.display === "none" ||
      style.visibility === "hidden" ||
      effOpacityByIdx[i] <= 0.01;
    // Note: display:contents has 0x0 rect on wrapper while children remain visible;
    // broken <img> elements can also collapse to 0x0 and still need auditing.
    const elTag = el.tagName.toLowerCase();
    const hasBox = docRect.width > 0 || docRect.height > 0 || style.display === "contents" || elTag === "img";
    visibleByIdx[i] =
      (parentIdx === null ? !isHiddenStyle : (parentVisible || style.visibility === "visible") && !isHiddenStyle) &&
      style.display !== "none" &&
      effOpacityByIdx[i] > 0.01 &&
      hasBox;

    // Ancestor clipping: track strict hidden/clip ancestors separately from scrollable overflow ancestors.
    let clipRect = parentIdx !== null ? clipRectByIdx[parentIdx] : null;
    let scrollClipRect = parentIdx !== null ? scrollClipRectByIdx[parentIdx] : null;
    let hasScrollXAnc = parentIdx !== null ? hasScrollXAncestorByIdx[parentIdx] : false;

    if (parentIdx !== null) {
      const pEl = rawNodes[parentIdx];
      const pStyle = styleByIdx[parentIdx];
      const pRect = rectByIdx[parentIdx];
      if (pEl !== docEl && pEl !== body) {
        const ox = pStyle.overflowX;
        const oy = pStyle.overflowY;
        if (ox === "hidden" || ox === "clip" || oy === "hidden" || oy === "clip") {
          // Apply clip along the clipped axis (use large span along non-clipped axis).
          const axisBox = {
            x: ox === "hidden" || ox === "clip" ? pRect.x : -1e6,
            y: oy === "hidden" || oy === "clip" ? pRect.y : -1e6,
            width: ox === "hidden" || ox === "clip" ? pRect.width : 2e6,
            height: oy === "hidden" || oy === "clip" ? pRect.height : 2e6,
          };
          clipRect = intersectRects(clipRect, axisBox);
        }
        if (ox === "auto" || ox === "scroll" || oy === "auto" || oy === "scroll") {
          scrollClipRect = intersectRects(scrollClipRect, pRect);
        }
        if (ox === "auto" || ox === "scroll") {
          hasScrollXAnc = true;
        }
      }
    }
    clipRectByIdx[i] = clipRect;
    scrollClipRectByIdx[i] = scrollClipRect;
    hasScrollXAncestorByIdx[i] = hasScrollXAnc;
  }

  // Second pass: assemble detailed element payloads.
  const INTERACTIVE_OR_MEDIA = [];
  const frameCandidates = [];

  for (let i = 0; i < rawNodes.length; i++) {
    const el = rawNodes[i];
    const tag = el.tagName.toLowerCase();
    const style = styleByIdx[i];
    const docRect = rectByIdx[i];
    const parentEl = logicalParent(el);
    const parentIdx = parentEl && elToIndex.has(parentEl) ? elToIndex.get(parentEl) : null;
    const prevIdx = el.previousElementSibling && elToIndex.has(el.previousElementSibling)
      ? elToIndex.get(el.previousElementSibling)
      : null;
    const nextIdx = el.nextElementSibling && elToIndex.has(el.nextElementSibling)
      ? elToIndex.get(el.nextElementSibling)
      : null;

    // Direct text nodes + line rects via Range API.
    let directChars = 0;
    let directTextParts = [];
    const textLineRects = [];
    let hasBlockChild = false;
    for (const child of el.childNodes) {
      if (child.nodeType === 3) {
        const raw = child.nodeValue || "";
        const collapsed = raw.replace(/\s+/g, " ").trim();
        if (collapsed.length > 0) {
          directChars += collapsed.length;
          directTextParts.push(collapsed);
          if (visibleByIdx[i] && !srOnlyByIdx[i] && textLineRects.length < maxLineRects) {
            try {
              const range = doc.createRange();
              range.selectNodeContents(child);
              const clientRects = range.getClientRects();
              for (let rIdx = 0; rIdx < clientRects.length && textLineRects.length < maxLineRects; rIdx++) {
                const cr = clientRects[rIdx];
                if (cr.width > 0.5 && cr.height > 0.5) {
                  textLineRects.push(rectFromDomRect(cr, sx, sy));
                }
              }
            } catch (_e) {
              // Ignore range errors on detached/odd nodes
            }
          }
        }
      } else if (child.nodeType === 1) {
        const cStyle = styleOf(child);
        if (!cStyle.display.startsWith("inline")) {
          hasBlockChild = true;
        }
      }
    }

    // For leaf block elements (no block children, e.g. <p> with <a>/<strong> inside),
    // collect total text length & line rects across inline descendants for typography rules.
    let blockChars = 0;
    const blockLineRects = [];
    const isLeafTextBlock = BLOCK_TAGS.has(tag) && !hasBlockChild;
    if (isLeafTextBlock && visibleByIdx[i] && !srOnlyByIdx[i]) {
      const fullText = cleanText(el.textContent || "", 5000);
      blockChars = fullText.length;
      if (blockChars > 0) {
        try {
          const walker = doc.createTreeWalker(el, NodeFilter.SHOW_TEXT);
          let tNode = walker.nextNode();
          while (tNode && blockLineRects.length < 40) {
            if ((tNode.nodeValue || "").trim().length > 0) {
              const range = doc.createRange();
              range.selectNodeContents(tNode);
              for (const cr of range.getClientRects()) {
                if (cr.width > 0.5 && cr.height > 0.5) {
                  blockLineRects.push(rectFromDomRect(cr, sx, sy));
                  if (blockLineRects.length >= 40) break;
                }
              }
            }
            tNode = walker.nextNode();
          }
        } catch (_e) {
          // Ignore walker errors
        }
      }
    }

    const lineCount = textLineRects.length > 0 ? countVisualLines(textLineRects) : countVisualLines(blockLineRects);
    const blockLineCount = countVisualLines(blockLineRects);

    // Foreground & ancestor background layers up to first opaque layer.
    const fgColor = normalizeColor(style.color);
    const bgLayers = [];
    let contrastIndeterminate = false;
    let indeterminateReason = "";
    const selfBgAlpha = parseAlphaFromNormalized(normalizeColor(style.backgroundColor));
    let hasOpaqueBg = false;

    let bgCur = el;
    while (bgCur && bgCur.nodeType === 1) {
      const bStyle = bgCur === el ? style : styleOf(bgCur);
      if (bStyle.backgroundImage && bStyle.backgroundImage !== "none") {
        contrastIndeterminate = true;
        indeterminateReason = "background-image";
      }
      if (bStyle.mixBlendMode && bStyle.mixBlendMode !== "normal") {
        contrastIndeterminate = true;
        indeterminateReason = indeterminateReason || "mix-blend-mode";
      }
      if (bStyle.filter && bStyle.filter !== "none") {
        contrastIndeterminate = true;
        indeterminateReason = indeterminateReason || "filter";
      }
      const bgClip = bStyle.backgroundClip || bStyle.webkitBackgroundClip || "";
      if (bgClip.includes("text")) {
        contrastIndeterminate = true;
        indeterminateReason = indeterminateReason || "background-clip:text";
      }
      const normBg = normalizeColor(bStyle.backgroundColor);
      const bgAlpha = parseAlphaFromNormalized(normBg);
      if (bgAlpha > 0) {
        // Account for element opacity on intermediate background layers.
        const layerOpacity = parseFloat(bStyle.opacity);
        if (Number.isFinite(layerOpacity) && layerOpacity < 1) {
          const m = normBg.match(/^rgba?\(([^,]+),([^,]+),([^,]+)(?:,([\d.]+))?\)$/i);
          if (m) {
            const effA = +((m[4] !== undefined ? parseFloat(m[4]) : 1) * layerOpacity).toFixed(4);
            bgLayers.push(`rgba(${m[1].trim()}, ${m[2].trim()}, ${m[3].trim()}, ${effA})`);
          } else {
            bgLayers.push(normBg);
          }
        } else {
          bgLayers.push(normBg);
          if (bgAlpha >= 1) {
            hasOpaqueBg = true;
            break;
          }
        }
      }
      bgCur = logicalParent(bgCur);
    }
    if (!hasOpaqueBg && inheritedBgLayers && inheritedBgLayers.length > 0) {
      bgLayers.push(...inheritedBgLayers);
    }

    const fontPx = parsePx(style.fontSize);
    let fontWeight = parseFloat(style.fontWeight);
    if (!Number.isFinite(fontWeight)) {
      fontWeight = style.fontWeight === "bold" ? 700 : 400;
    }
    const lineHeightRaw = style.lineHeight;
    const lineHeightPx = lineHeightRaw === "normal" ? +(fontPx * 1.2).toFixed(2) : parsePx(lineHeightRaw);

    const hasBorder =
      (parsePx(style.borderTopWidth) > 0 && style.borderTopStyle !== "none" && parseAlphaFromNormalized(normalizeColor(style.borderTopColor)) > 0) ||
      (parsePx(style.borderRightWidth) > 0 && style.borderRightStyle !== "none" && parseAlphaFromNormalized(normalizeColor(style.borderRightColor)) > 0) ||
      (parsePx(style.borderBottomWidth) > 0 && style.borderBottomStyle !== "none" && parseAlphaFromNormalized(normalizeColor(style.borderBottomColor)) > 0) ||
      (parsePx(style.borderLeftWidth) > 0 && style.borderLeftStyle !== "none" && parseAlphaFromNormalized(normalizeColor(style.borderLeftColor)) > 0);

    const hasBg =
      parseAlphaFromNormalized(normalizeColor(style.backgroundColor)) > 0 ||
      (style.backgroundImage && style.backgroundImage !== "none");

    const interactive = isInteractiveElement(el, style);
    const disabled = Boolean(el.disabled || el.getAttribute("aria-disabled") === "true");
    const selector = buildUniqueSelector(el);

    let imageInfo = null;
    if (tag === "img") {
      imageInfo = {
        src: el.getAttribute("src") || "",
        alt_present: el.hasAttribute("alt"),
        alt: el.getAttribute("alt") || "",
        complete: Boolean(el.complete),
        naturalWidth: el.naturalWidth || 0,
        naturalHeight: el.naturalHeight || 0,
        renderedWidth: docRect.width,
        renderedHeight: docRect.height,
      };
    }

    const elemRecord = {
      index: i,
      parent_index: parentIdx,
      prev_sibling_index: prevIdx,
      next_sibling_index: nextIdx,
      tag: tag,
      id_attr: el.id || "",
      role: (el.getAttribute("role") || "").toLowerCase(),
      type_attr: (el.getAttribute("type") || "").toLowerCase(),
      disabled: disabled,
      selector: selector,
      text_snippet: cleanText(directTextParts.join(" ") || el.textContent || "", 60),
      direct_text_snippet: cleanText(directTextParts.join(" "), 60),
      rect: docRect,
      visible: visibleByIdx[i],
      sr_only: srOnlyByIdx[i],
      effective_opacity: effOpacityByIdx[i],
      style: {
        display: style.display,
        position: style.position,
        visibility: style.visibility,
        overflow_x: style.overflowX,
        overflow_y: style.overflowY,
        text_overflow: style.textOverflow,
        white_space: style.whiteSpace,
        font_size: +fontPx.toFixed(2),
        font_weight: fontWeight,
        line_height_raw: lineHeightRaw,
        line_height_px: +lineHeightPx.toFixed(2),
        opacity: parseFloat(style.opacity) || 0,
        object_fit: style.objectFit || "fill",
        z_index: style.zIndex,
        margin_top: parsePx(style.marginTop),
        margin_right: parsePx(style.marginRight),
        margin_bottom: parsePx(style.marginBottom),
        margin_left: parsePx(style.marginLeft),
        padding_top: parsePx(style.paddingTop),
        padding_right: parsePx(style.paddingRight),
        padding_bottom: parsePx(style.paddingBottom),
        padding_left: parsePx(style.paddingLeft),
        row_gap: parsePx(style.rowGap),
        column_gap: parsePx(style.columnGap),
        border_top: parsePx(style.borderTopWidth),
        border_right: parsePx(style.borderRightWidth),
        border_bottom: parsePx(style.borderBottomWidth),
        border_left: parsePx(style.borderLeftWidth),
        has_visible_border: hasBorder,
        has_visible_background: hasBg,
        has_scrollable_x_ancestor: hasScrollXAncestorByIdx[i],
      },
      text_line_rects: textLineRects,
      line_count: lineCount,
      char_count: directChars,
      is_leaf_text_block: isLeafTextBlock,
      block_char_count: blockChars,
      block_line_count: blockLineCount,
      block_line_rects: blockLineRects,
      interactive: interactive,
      inline_in_text: interactive ? isInlineInRunningText(el, style, body, docEl, styleOf) : false,
      has_accessible_name: computeHasAccessibleName(
        el,
        tag,
        (el.getAttribute("role") || "").toLowerCase(),
        (el.getAttribute("type") || "").toLowerCase()
      ),
      scroll_width: el.scrollWidth || 0,
      scroll_height: el.scrollHeight || 0,
      client_width: el.clientWidth || 0,
      client_height: el.clientHeight || 0,
      clip_rect: clipRectByIdx[i],
      scroll_clip_rect: scrollClipRectByIdx[i],
      fg_color: fgColor,
      bg_layers: bgLayers,
      self_bg_alpha: selfBgAlpha,
      contrast_indeterminate: contrastIndeterminate,
      indeterminate_reason: indeterminateReason,
      image: imageInfo,
      data_uiqa_ignore: el.getAttribute("data-uiqa-ignore"),
    };
    elements.push(elemRecord);
    domList.push(el);

    if (interactive && visibleByIdx[i] && !srOnlyByIdx[i] && !disabled && docRect.width > 0 && docRect.height > 0) {
      INTERACTIVE_OR_MEDIA.push(i);
    }
    if (tag === "iframe" && visibleByIdx[i] && !srOnlyByIdx[i] && docRect.width > 1 && docRect.height > 1) {
      frameCandidates.push({ index: i, el, selector, style, docRect });
    }
  }

  // Detect text rendered directly over sibling/overlapping <img>, <canvas>, or <video> media.
  const mediaBoxes = [];
  for (let i = 0; i < elements.length; i++) {
    const rec = elements[i];
    if (!rec.visible || rec.sr_only) continue;
    if ((rec.tag === "img" || rec.tag === "canvas" || rec.tag === "video") && rec.rect.width > 0 && rec.rect.height > 0) {
      mediaBoxes.push(rec);
    }
  }
  if (mediaBoxes.length > 0) {
    for (let i = 0; i < elements.length; i++) {
      const rec = elements[i];
      if (rec.contrast_indeterminate || !rec.visible || rec.sr_only || rec.char_count <= 0) continue;
      if (rec.self_bg_alpha >= 0.99 || !rec.text_line_rects || rec.text_line_rects.length === 0) continue;
      for (const m of mediaBoxes) {
        if (m.index === rec.index) continue;
        const mr = m.rect;
        const hitsLine = rec.text_line_rects.some((lr) => {
          const ix1 = Math.max(lr.x, mr.x);
          const iy1 = Math.max(lr.y, mr.y);
          const ix2 = Math.min(lr.x + lr.width, mr.x + mr.width);
          const iy2 = Math.min(lr.y + lr.height, mr.y + mr.height);
          return ix2 > ix1 + 1 && iy2 > iy1 + 1;
        });
        if (hitsLine) {
          rec.contrast_indeterminate = true;
          rec.indeterminate_reason = "overlapping-media";
          break;
        }
      }
    }
  }

  // Hit-test up to 250 visible enabled interactive elements by scrolling center into view.
  const hitTests = [];
  for (let h = 0; h < INTERACTIVE_OR_MEDIA.length && hitTests.length < maxHitTests; h++) {
    const idx = INTERACTIVE_OR_MEDIA[h];
    const el = domList[idx];
    const rec = elements[idx];
    try {
      el.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
      const vr = el.getBoundingClientRect();
      if (vr.width <= 0 || vr.height <= 0) continue;
      const cx = vr.left + vr.width / 2;
      const cy = vr.top + vr.height / 2;
      if (cx < 0 || cy < 0 || cx >= win.innerWidth || cy >= win.innerHeight) continue;
      const topEl = deepElementFromPoint(cx, cy);
      if (!topEl) continue;
      const topIdx = elToIndex.has(topEl) ? elToIndex.get(topEl) : null;
      const topSel = topIdx !== null ? elements[topIdx].selector : buildUniqueSelector(topEl);
      const related = isRelatedToInteractive(el, topEl);
      hitTests.push({
        element_index: idx,
        selector: rec.selector,
        topmost_index: topIdx,
        topmost_selector: topSel,
        is_self_or_related: related,
        center: { x: +cx.toFixed(2), y: +cy.toFixed(2) },
      });
    } catch (_e) {
      // Skip non-hittable elements
    }
  }

  // Fixed / sticky elements at rest & bottom-scroll occlusion check on last 10 content boxes.
  const fixedIndices = [];
  for (let i = 0; i < elements.length; i++) {
    const rec = elements[i];
    if (
      rec.visible &&
      !rec.sr_only &&
      (rec.style.position === "fixed" || rec.style.position === "sticky") &&
      rec.rect.width > 0 &&
      rec.rect.height > 0
    ) {
      fixedIndices.push(i);
    }
  }

  const fixedElements = fixedIndices.map((idx) => {
    const rec = elements[idx];
    return {
      element_index: idx,
      selector: rec.selector,
      position: rec.style.position,
      rect: rec.rect,
      height_ratio: +(rec.rect.height / Math.max(1, win.innerHeight)).toFixed(4),
    };
  });

  // Collect candidate bottom-most text/control elements that are not inside fixed/sticky boxes.
  function insideFixedAncestor(idx) {
    let cur = idx;
    const fixedSet = new Set(fixedIndices);
    while (cur !== null && cur !== undefined) {
      if (fixedSet.has(cur)) return true;
      cur = elements[cur].parent_index;
    }
    return false;
  }

  const bottomCandidates = [];
  for (let i = 0; i < elements.length; i++) {
    const rec = elements[i];
    if (!rec.visible || rec.sr_only || rec.rect.width <= 1 || rec.rect.height <= 1) continue;
    if (insideFixedAncestor(i)) continue;
    if (rec.char_count > 0 || rec.interactive) {
      bottomCandidates.push(i);
    }
  }
  bottomCandidates.sort((a, b) => (elements[b].rect.y + elements[b].rect.height) - (elements[a].rect.y + elements[a].rect.height));
  const last10Indices = bottomCandidates.slice(0, 10);

  // Scroll to bottom to capture final resting occlusion against fixed bars.
  const scrollTargetY = Math.max(0, docEl.scrollHeight - win.innerHeight);
  win.scrollTo(0, scrollTargetY);

  const bottomFixedRects = fixedIndices.map((idx) => {
    const r = domList[idx].getBoundingClientRect();
    return {
      element_index: idx,
      selector: elements[idx].selector,
      position: elements[idx].style.position,
      viewport_rect: {
        x: +r.left.toFixed(2),
        y: +r.top.toFixed(2),
        width: +r.width.toFixed(2),
        height: +r.height.toFixed(2),
      },
    };
  });

  const bottomCoveredChecks = [];
  const fixedSet = new Set(fixedIndices);
  for (const idx of last10Indices) {
    const el = domList[idx];
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) continue;
    const cx = r.left + r.width / 2;
    const cy = r.top + r.height / 2;
    if (cx < 0 || cy < 0 || cx >= win.innerWidth || cy >= win.innerHeight) continue;
    const topEl = deepElementFromPoint(cx, cy);
    if (!topEl) continue;
    // Walk up from topmost element to see if it belongs to any fixed/sticky element.
    let coveredByFixedIdx = null;
    let walker = topEl;
    while (walker && walker.nodeType === 1) {
      const wIdx = elToIndex.get(walker);
      if (wIdx !== undefined && fixedSet.has(wIdx)) {
        coveredByFixedIdx = wIdx;
        break;
      }
      walker = logicalParent(walker);
    }
    bottomCoveredChecks.push({
      element_index: idx,
      selector: elements[idx].selector,
      text_snippet: elements[idx].text_snippet,
      covered_by_fixed: coveredByFixedIdx !== null && !isRelatedToInteractive(el, topEl),
      coverer_selector: coveredByFixedIdx !== null ? elements[coveredByFixedIdx].selector : "",
    });
  }

  // Restore original scroll position.
  win.scrollTo(origScrollX, origScrollY);

  // Coarse vertical coverage grid (25px bands) for empty-region detection.
  const totalHeight = Math.max(docEl.scrollHeight || 0, body ? body.scrollHeight : 0, win.innerHeight);
  const bandPx = 25;
  const numBands = Math.ceil(totalHeight / bandPx);
  const occupied = new Array(numBands).fill(false);

  for (let i = 0; i < elements.length; i++) {
    const rec = elements[i];
    if (!rec.visible || rec.sr_only) continue;
    if (rec.tag === "html" || rec.tag === "body") continue;
    if (rec.rect.width <= 0 || rec.rect.height <= 0) continue;
    const isVisualContent =
      rec.char_count > 0 ||
      rec.interactive ||
      ["img", "svg", "canvas", "video", "hr"].includes(rec.tag) ||
      ((rec.style.has_visible_background || rec.style.has_visible_border) && rec.rect.height < totalHeight * 0.85);
    if (!isVisualContent) continue;
    const startBand = Math.max(0, Math.floor(rec.rect.y / bandPx));
    const endBand = Math.min(numBands - 1, Math.floor((rec.rect.y + rec.rect.height) / bandPx));
    for (let b = startBand; b <= endBand; b++) {
      occupied[b] = true;
    }
  }

  const emptyBands = [];
  let runStart = null;
  for (let b = 0; b <= numBands; b++) {
    const isEmpty = b < numBands && !occupied[b];
    if (isEmpty && runStart === null) {
      runStart = b;
    } else if (!isEmpty && runStart !== null) {
      const yStart = runStart * bandPx;
      const yEnd = Math.min(totalHeight, b * bandPx);
      const height = +(yEnd - yStart).toFixed(2);
      if (height >= 200) {
        emptyBands.push({ y_start: yStart, y_end: yEnd, height });
      }
      runStart = null;
    }
  }

  const docStyle = styleOf(docEl);
  const bodyStyle = body ? styleOf(body) : null;
  const metaViewport = doc.querySelector('meta[name="viewport"]');
  const visualVp = win.visualViewport;

  // Recursively probe visible same-origin iframes (skip cross-origin safely).
  const frames = [];
  for (const fc of frameCandidates) {
    const fEl = fc.el;
    const fStyle = fc.style;
    const fRect = fc.docRect;
    const bLeft = parsePx(fStyle.borderLeftWidth);
    const bRight = parsePx(fStyle.borderRightWidth);
    const bTop = parsePx(fStyle.borderTopWidth);
    const bBottom = parsePx(fStyle.borderBottomWidth);
    const pLeft = parsePx(fStyle.paddingLeft);
    const pRight = parsePx(fStyle.paddingRight);
    const pTop = parsePx(fStyle.paddingTop);
    const pBottom = parsePx(fStyle.paddingBottom);
    const contentRect = {
      x: +(fRect.x + bLeft + pLeft).toFixed(2),
      y: +(fRect.y + bTop + pTop).toFixed(2),
      width: Math.max(0, +(fRect.width - bLeft - bRight - pLeft - pRight).toFixed(2)),
      height: Math.max(0, +(fRect.height - bTop - bBottom - pTop - pBottom).toFixed(2)),
    };
    if (contentRect.width <= 1 || contentRect.height <= 1) continue;

    if (depth >= budget.maxDepth || budget.framesVisited >= budget.maxFrames || budget.remaining <= 0) {
      frames.push({
        frame_selector: fc.selector,
        frame_element_index: fc.index,
        accessible: false,
        reason: budget.remaining <= 0 ? "element-budget-exhausted" : "frame-limit-reached",
        frame_rect: fRect,
        content_rect: contentRect,
        scroll_x: 0,
        scroll_y: 0,
        snapshot: null,
      });
      continue;
    }

    let childWin = null;
    let childDoc = null;
    let childScrollX = 0;
    let childScrollY = 0;
    let accessErr = false;
    try {
      childWin = fEl.contentWindow;
      childDoc = fEl.contentDocument || (childWin ? childWin.document : null);
      if (!childWin || !childDoc || !childDoc.documentElement) {
        accessErr = true;
      } else {
        void childDoc.documentElement.tagName;
        childScrollX = childWin.scrollX || childWin.pageXOffset || 0;
        childScrollY = childWin.scrollY || childWin.pageYOffset || 0;
      }
    } catch (_e) {
      accessErr = true;
    }

    if (accessErr) {
      frames.push({
        frame_selector: fc.selector,
        frame_element_index: fc.index,
        accessible: false,
        reason: "cross-origin-or-blocked",
        frame_rect: fRect,
        content_rect: contentRect,
        scroll_x: 0,
        scroll_y: 0,
        snapshot: null,
      });
      continue;
    }

    budget.framesVisited++;
    const childSnap = probeDocument(childWin, childDoc, depth + 1, budget, elements[fc.index].bg_layers);
    if (!childSnap) {
      frames.push({
        frame_selector: fc.selector,
        frame_element_index: fc.index,
        accessible: false,
        reason: "empty-frame-document",
        frame_rect: fRect,
        content_rect: contentRect,
        scroll_x: 0,
        scroll_y: 0,
        snapshot: null,
      });
      continue;
    }
    frames.push({
      frame_selector: fc.selector,
      frame_element_index: fc.index,
      accessible: true,
      reason: "",
      frame_rect: fRect,
      content_rect: contentRect,
      scroll_x: +(childWin.scrollX || childWin.pageXOffset || childScrollX).toFixed(2),
      scroll_y: +(childWin.scrollY || childWin.pageYOffset || childScrollY).toFixed(2),
      snapshot: childSnap,
    });
  }
  if (frameCandidates.length > 0) {
    win.scrollTo(origScrollX, origScrollY);
  }

  return {
    schema_version: 1,
    url: (win.location && win.location.href) || "",
    title: doc.title || "",
    scheme: opts.scheme || (win.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"),
    viewport: {
      name: opts.viewportName || `${win.innerWidth}x${win.innerHeight}`,
      width: opts.viewportWidth || win.innerWidth,
      height: opts.viewportHeight || win.innerHeight,
      inner_width: win.innerWidth,
      inner_height: win.innerHeight,
      visual_width: visualVp ? +visualVp.width.toFixed(2) : win.innerWidth,
      visual_height: visualVp ? +visualVp.height.toFixed(2) : win.innerHeight,
      device_pixel_ratio: win.devicePixelRatio || 1,
    },
    document: {
      client_width: docEl.clientWidth,
      client_height: docEl.clientHeight,
      scroll_width: Math.max(docEl.scrollWidth || 0, body ? body.scrollWidth : 0),
      doc_el_scroll_width: docEl.scrollWidth || 0,
      body_scroll_width: body ? body.scrollWidth || 0 : 0,
      scroll_height: totalHeight,
      html_overflow_x: docStyle.overflowX,
      body_overflow_x: bodyStyle ? bodyStyle.overflowX : "visible",
      root_color_scheme: docStyle.colorScheme || "normal",
      viewport_meta_present: Boolean(metaViewport),
      viewport_meta_content: metaViewport ? (metaViewport.getAttribute("content") || "") : "",
    },
    truncated: truncated || frames.some((f) => f.snapshot && f.snapshot.truncated),
    total_elements_seen: totalSeen,
    elements: elements,
    hit_tests: hitTests,
    fixed_elements: fixedElements,
    bottom_scroll_state: {
      scroll_y: scrollTargetY,
      fixed_rects: bottomFixedRects,
      last10_checks: bottomCoveredChecks,
    },
    coverage_grid: {
      band_px: bandPx,
      total_height: totalHeight,
      empty_bands: emptyBands,
    },
    frames: frames,
  };
  }

  const budget = {
    remaining: maxElements,
    framesVisited: 0,
    maxFrames: maxFrames,
    maxDepth: maxFrameDepth,
  };
  return probeDocument(window, document, 0, budget, []);
}
