// Runs inside the page (it is sent there as text, so it must not use anything outside).
// Looks at what is drawn and gives back what is wrong, per check.

export function audit({ bests, chosen }) {
  const found = { header: [], contrast: [], sideways: [], cut: [], empty: [], words: [], best: [] };
  const root = document.documentElement;
  const dialog = document.querySelector("dialog[open]");
  const scroll = [window.scrollX, window.scrollY];
  const squeeze = (text) => (text ?? "").replace(/\s+/g, " ").trim();
  // Draw what the browser skips while out of sight, and let every element be hit.
  const hitTest = document.createElement("style");
  hitTest.textContent = "*{pointer-events:auto!important}.pw{content-visibility:visible!important}";
  document.head.append(hitTest);
  const say = (element) => {
    const tag = element.tagName.toLowerCase();
    const name = element.getAttribute("class") ?? element.getAttribute("data-chart") ?? "";
    return `<${tag}${name ? ` ${name.slice(0, 30)}` : ""}> "${squeeze(element.textContent).slice(0, 50)}"`;
  };

  // --- name, logo and the seven links ------------------------------------------------------
  const header = document.querySelector("header");
  if (!header || !squeeze(header.innerText).includes("Racing Data Center")) found.header.push("no name in the header");
  const logo = header?.querySelector("svg path")?.closest("svg");
  if (!logo || logo.getBoundingClientRect().width < 16) found.header.push("no logo in the header");
  const links = [...(header?.querySelectorAll("nav a") ?? [])];
  const names = links.map((a) => squeeze(a.textContent)).join(", ");
  if (names !== "Home, After the drive, Lap, Car, Race, Month, Live") found.header.push(`the links are: ${names || "none"}`);
  if (links.some((a) => !a.getBoundingClientRect().width)) found.header.push("a link isn't visible");

  // --- NaN, undefined, null, Infinity, [object -------------------------------------------
  const bad = /NaN|\bundefined\b|\bnull\b|Infinity|\[object/;
  const badValue = /NaN|undefined|\bnull\b|Infinity|\[object/;
  const texts = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const element = node.parentElement;
    if (!node.textContent.trim() || element.closest("script, style")) continue;
    if (bad.test(node.textContent)) found.words.push(`text ${say(element)}`);
    texts.push([node, element]);
  }
  for (const element of [document.body, ...document.body.querySelectorAll("*")]) {
    const drawing = element instanceof SVGElement;
    for (const { name, value } of element.attributes) {
      if (!(drawing || /^(aria-|data-|title|alt|class|style|value|href)/.test(name))) continue;
      if (name !== "href" && badValue.test(value)) {
        found.words.push(`attribute ${name}="${value.slice(0, 60)}" of <${element.tagName.toLowerCase()}>`);
      }
    }
    if (element.matches("input, select, textarea") && bad.test(element.value)) found.words.push(`value of ${say(element)}`);
  }
  if (bad.test(document.title)) found.words.push(`title ${document.title}`);

  // --- sideways scrolling ----------------------------------------------------------------
  if (root.scrollWidth > root.clientWidth + 1) {
    const wide = [...document.body.querySelectorAll("*")].find((e) => {
      const r = e.getBoundingClientRect();
      return r.width && r.right > root.clientWidth + 1 && !(e instanceof SVGElement);
    });
    found.sideways.push(`the page is ${root.scrollWidth} px wide in a window of ${root.clientWidth}${wide ? `; sticks out: <${wide.tagName.toLowerCase()} ${wide.className}>` : ""}`);
  }
  for (const element of document.body.querySelectorAll("*")) {
    if (element instanceof SVGElement || element.matches("input, select, textarea")) continue;
    if (element.scrollWidth <= element.clientWidth + 1 || !element.clientWidth) continue;
    if (["auto", "scroll"].includes(getComputedStyle(element).overflowX)) {
      found.sideways.push(`<${element.tagName.toLowerCase()} ${element.className}> scrolls sideways: ${element.scrollWidth} px in ${element.clientWidth}`);
    }
  }

  // --- empty charts ----------------------------------------------------------------------
  const drawn = (svg) => {
    if ([...svg.querySelectorAll("path[d]")].some((p) => !p.closest("clipPath, defs") && /[LHVCSQTAlhvcsqta]/.test(p.getAttribute("d")))) return true;
    if (svg.querySelector("circle, polyline, polygon")) return true;
    return [...svg.querySelectorAll("rect")].some((r) => {
      const fill = r.getAttribute("fill") ?? "";
      return !r.closest("clipPath, defs") && Number(r.getAttribute("width")) > 0 && Number(r.getAttribute("height")) > 0 &&
        fill !== "transparent" && Number(r.getAttribute("opacity") ?? r.getAttribute("fill-opacity") ?? 1) > 0.5;
    });
  };
  for (const svg of document.querySelectorAll("svg[data-chart]")) {
    if (!drawn(svg)) found.empty.push(`chart "${svg.dataset.chart}" has no line, point or bar`);
    else if (svg.textContent.includes("No data in this part")) found.empty.push(`chart "${svg.dataset.chart}" says it has no data`);
  }
  for (const svg of document.querySelectorAll("svg[data-map]")) {
    const road = [...svg.querySelectorAll("[data-part=road]")].some((p) => /L/.test(p.getAttribute("d") ?? ""));
    if (!road) found.empty.push(`map "${svg.dataset.map}" has no road`);
  }
  for (const svg of document.querySelectorAll("main svg:not([data-chart]):not([data-map])")) {
    const r = svg.getBoundingClientRect();
    if (r.width > 100 && r.height > 60 && !svg.querySelector("path, rect, circle, line, text, polygon, polyline")) {
      found.empty.push(`an empty drawing of ${Math.round(r.width)} x ${Math.round(r.height)} px`);
    }
  }

  // --- the texts that can be seen: cut off, contrast, best laps --------------------------
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const paint = canvas.getContext("2d", { willReadFrequently: true });
  const colours = new Map();
  const rgba = (css) => {
    if (!css || css === "none" || css.startsWith("url(")) return null;
    if (!colours.has(css)) {
      paint.clearRect(0, 0, 1, 1);
      paint.fillStyle = css;
      paint.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = paint.getImageData(0, 0, 1, 1).data;
      colours.set(css, [r, g, b, a / 255]);
    }
    return colours.get(css);
  };
  const over = (top, alpha, below) => [0, 1, 2].map((i) => top[i] * alpha + below[i] * (1 - alpha));
  const light = (c) => {
    const [r, g, b] = c.map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ratio = (a, b) => {
    const [x, y] = [light(a), light(b)].sort((p, q) => q - p);
    return (x + 0.05) / (y + 0.05);
  };
  const styles = new Map();
  const style = (element) => {
    let s = styles.get(element);
    if (!s) styles.set(element, (s = getComputedStyle(element)));
    return s;
  };
  const opacity = (element) => {
    let all = 1;
    for (let e = element; e; e = e.parentElement) all *= Number(style(e).opacity);
    return all;
  };
  /** What an element paints under a text: [colour, alpha], or null. */
  const layer = (e) => {
    const s = style(e);
    let colour;
    let alpha = opacity(e);
    if (e instanceof SVGElement && !(e instanceof SVGSVGElement)) {
      if (e.closest("text")) return null;
      const stroked = s.fill === "none";
      colour = rgba(stroked ? s.stroke : s.fill);
      alpha *= Number(stroked ? s.strokeOpacity : s.fillOpacity);
    } else colour = rgba(s.backgroundColor);
    return colour && colour[3] * alpha > 0 ? [colour, colour[3] * alpha] : null;
  };
  const page = rgba(style(root).backgroundColor)?.[3] ? rgba(style(root).backgroundColor)
    : rgba(style(document.body).backgroundColor)?.[3] ? rgba(style(document.body).backgroundColor) : [255, 255, 255, 1];
  const floating = new Map();
  const floats = (element) => {
    if (!element || element === document.body) return false;
    if (!floating.has(element)) {
      floating.set(element, ["absolute", "fixed", "sticky"].includes(style(element).position) || floats(element.parentElement));
    }
    return floating.get(element);
  };
  /** The colours behind a text, at one or more of its places. */
  const behind = (element, rect) => {
    const inSvg = element instanceof SVGElement;
    if (!inSvg && !floats(element)) {
      const chain = [];
      for (let e = element; e; e = e.parentElement) chain.unshift(e);
      let colour = page;
      for (const e of chain) {
        const l = layer(e);
        if (l) colour = over(l[0], l[1], colour);
      }
      return [colour];
    }
    let box = rect();
    if (box.top < 70 || box.bottom > innerHeight - 4 || box.left < 0 || box.right > innerWidth) {
      element.scrollIntoView({ block: "center", inline: "nearest" });
      box = rect();
    }
    const y = box.top + box.height / 2;
    const xs = inSvg ? [box.left + Math.min(4, box.width / 2), box.left + box.width / 2, box.right - Math.min(4, box.width / 2)] : [box.left + box.width / 2];
    return xs.flatMap((x) => {
      const stack = document.elementsFromPoint(x, y);
      let at = stack.indexOf(element);
      if (at < 0) at = stack.findIndex((e) => element.contains(e) || e.contains(element));
      if (at < 0) return []; // covered or outside: the cut-off check speaks of that
      let colour = page;
      for (const e of stack.slice(at).reverse()) {
        const l = layer(e);
        if (l) colour = over(l[0], l[1], colour);
      }
      return [colour];
    });
  };

  const contrast = (element, rect, text) => {
    if (element.closest("button:disabled, input:disabled, select:disabled")) return; // inactive, not text to read
    const s = style(element);
    const inSvg = element instanceof SVGElement;
    const colour = rgba(inSvg ? s.fill : s.color);
    if (!colour) return;
    const alpha = colour[3] * opacity(element) * (inSvg ? Number(s.fillOpacity) : 1);
    if (alpha < 0.05) return;
    const lowest = Math.min(21, ...behind(element, rect).map((bg) => ratio(over(colour, alpha, bg), bg)));
    if (lowest < 4.5) {
      const what = element.closest("[data-chart], [data-map]");
      found.contrast.push(`${lowest.toFixed(2)}:1 for "${text.slice(0, 40)}" in <${element.tagName.toLowerCase()} ${element.getAttribute("class") ?? ""}>${what ? ` of "${what.dataset.chart ?? what.dataset.map}"` : ""}`);
    }
  };

  /** Written for screen readers only: nothing of it is on the screen. */
  const unseen = (element) => {
    for (let e = element; e && e !== document.body; e = e.parentElement) {
      const s = style(e);
      if (s.position === "absolute" && s.overflow === "hidden" && e.offsetWidth <= 1 && e.offsetHeight <= 1) return true;
    }
    return false;
  };

  const seen = [];
  const range = document.createRange();
  for (const [node, element] of texts) {
    if (element.closest("title, desc, option, noscript")) continue;
    if (dialog && !dialog.contains(element)) continue;
    if (!element.checkVisibility({ opacityProperty: true, visibilityProperty: true }) || unseen(element)) continue;
    range.selectNodeContents(node);
    const rects = [...range.getClientRects()].filter((r) => r.width > 1 && r.height > 1);
    if (rects.length) seen.push([node, element, rects, squeeze(node.textContent)]);
  }

  // Cut off: a text that reaches out of what hides it, or past the window.
  for (const [, element, rects, text] of seen) {
    const inSvg = element instanceof SVGElement;
    // The replay's camera follows the car: the numbers of far zones are meant to be outside.
    if (element.closest("[data-part=signs]")) continue;
    // So are those of the zones outside the selected part, which the map moves away from.
    // The page marks them by fading their ring; the number itself stays readable.
    const sign = element.closest("[data-map] [data-zone]");
    if (Number(sign?.querySelector("circle")?.getAttribute("stroke-opacity") ?? 1) < 1) continue;
    let across = true;
    let down = true;
    let why = null;
    for (let e = element; e && e !== document.body && !why; e = e.parentElement) {
      const s = style(e);
      const box = e.getBoundingClientRect();
      const svgClips = e instanceof SVGSVGElement && s.overflow !== "visible";
      if (e instanceof SVGElement && !(e instanceof SVGSVGElement)) continue;
      const scrollsX = ["auto", "scroll"].includes(s.overflowX);
      const scrollsY = ["auto", "scroll"].includes(s.overflowY);
      if (across && (["hidden", "clip"].includes(s.overflowX) || svgClips) && rects.some((r) => r.right > box.right + 1 || r.left < box.left - 1)) why = `at the side of <${e.tagName.toLowerCase()} ${e.getAttribute("class") ?? ""}>`;
      if (down && (["hidden", "clip"].includes(s.overflowY) || svgClips) && rects.some((r) => r.bottom > box.bottom + 3 || r.top < box.top - 3)) why = `above or below <${e.tagName.toLowerCase()} ${e.getAttribute("class") ?? ""}>`;
      across &&= !scrollsX; // what is scrolled out of sight isn't cut
      down &&= !scrollsY;
    }
    if (!why && across && rects.some((r) => r.right > root.clientWidth + 1 || r.left < -1)) why = "past the edge of the window";
    if (!why && inSvg && text.endsWith("…")) why = "shortened in the drawing";
    if (why) found.cut.push(`"${text.slice(0, 40)}" ${why}`);
  }
  for (const element of document.body.querySelectorAll("*")) {
    if (element instanceof SVGElement || !element.clientWidth || element.scrollWidth <= element.clientWidth + 1) continue;
    if (style(element).textOverflow === "ellipsis") found.cut.push(`shortened: ${say(element)}`);
  }

  // A best lap with its session type and car type next to it.
  const picker = squeeze(document.querySelector(".pick .sesb")?.textContent).toLowerCase();
  for (const [, element, , text] of seen) {
    if (element instanceof SVGElement) continue;
    const matches = bests.filter((b) => text.includes(b.text));
    if (!matches.length) continue;
    // A row holds them beside its button; anywhere else the nearest block has to.
    const block = element.closest(".lap-drive, .prow, .srow, tr") ??
      element.closest("p, .stats > div, button, .last > div, .head") ?? element.parentElement;
    const here = squeeze(block.textContent).toLowerCase();
    const has = (t, b) => t.includes(b.type) && t.includes(b.car);
    if (!matches.some((b) => has(here, b) || (b.uid === chosen && has(picker, b)))) {
      found.best.push(`${matches[0].text} without "${matches[0].type}" and "${matches[0].car}": "${here.slice(0, 80)}"`);
    }
  }

  for (const [, element, , text] of seen) {
    range.selectNodeContents(element);
    contrast(element, () => element.getBoundingClientRect(), text);
  }
  for (const field of document.querySelectorAll("main select, main input:not([type=checkbox]):not([type=range]), dialog input")) {
    if ((dialog && !dialog.contains(field)) || !field.checkVisibility()) continue;
    const text = field.tagName === "SELECT" ? (field.selectedOptions[0]?.textContent ?? "") : field.value;
    if (text) contrast(field, () => field.getBoundingClientRect(), text);
  }

  hitTest.remove();
  window.scrollTo(...scroll);
  for (const key in found) found[key] = [...new Set(found[key])].slice(0, 12);
  return found;
}

/** True when the page shown is still the empty one of a task that hasn't arrived. */
export function placeholder() {
  const rest = [...(document.querySelector("main")?.children ?? [])].filter((e) => !e.classList.contains("pick"));
  return rest.length === 1 && rest[0].classList.contains("head") && ["Lap", "Car"].includes(rest[0].textContent.trim());
}
