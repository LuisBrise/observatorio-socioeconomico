// Componentes de visualización del observatorio.
//
// Se escriben como una fábrica que recibe sus dependencias (Plot y document) para que el
// mismo código funcione en Quarto (OJS), en Observable Framework y en pruebas con Node.
// Uso en Quarto:   charts = (await import("/components/charts.js")).createCharts({Plot, document})
//
// Reglas del sistema visual (docs/diseno/09-dashboards-iniciales.md §6):
// contexto en gris y foco en color; líneas de 2px; marcadores ≥ 8px con anillo del color de
// superficie; etiquetas directas selectivas + leyenda cuando hay ≥ 2 series; texto en tinta,
// nunca en el color de la serie; una sola escala vertical; fuente y procedencia en cada gráfica.

const DEFAULT_TOKENS = {
  surface: "#fcfcfb", ink: "#0b0b0b", ink2: "#52514e", muted: "#898781", grid: "#e1e0d9",
  axis: "#c3c2b7", context: "#c9c8c0", band: "rgba(82, 81, 78, 0.12)", focus: "#4a3aa7",
  compare: "#c98500", ord1: "#b3abeb", ord2: "#7c6fd6", ord3: "#4a3aa7",
  div1: "#854f00", div2: "#dca23a", div3: "#e2e1dc", div4: "#a399ea", div5: "#4a3aa7",
  font: "system-ui, -apple-system, 'Segoe UI', sans-serif",
};

const TOKEN_VARS = {
  surface: "--obs-surface", ink: "--obs-ink", ink2: "--obs-ink-2", muted: "--obs-muted",
  grid: "--obs-grid", axis: "--obs-axis", context: "--obs-context", band: "--obs-band",
  focus: "--obs-focus", compare: "--obs-compare", font: "--obs-font",
  ord1: "--obs-ord-1", ord2: "--obs-ord-2", ord3: "--obs-ord-3",
  div1: "--obs-div-1", div2: "--obs-div-2", div3: "--obs-div-3", div4: "--obs-div-4", div5: "--obs-div-5",
};

export function readTokens(doc = globalThis.document) {
  const t = { ...DEFAULT_TOKENS };
  if (!doc?.body || typeof getComputedStyle === "undefined") return t;
  const style = getComputedStyle(doc.body);
  for (const [k, v] of Object.entries(TOKEN_VARS)) {
    const val = style.getPropertyValue(v).trim();
    if (val) t[k] = val;
  }
  return t;
}

// Generador para OJS: emite tokens nuevos cuando cambia el tema (claro/oscuro).
export function themeTokens(Generators, doc = globalThis.document) {
  return Generators.observe((notify) => {
    notify(readTokens(doc));
    const mo = new MutationObserver(() => notify(readTokens(doc)));
    mo.observe(doc.body, { attributes: true, attributeFilter: ["class", "data-theme"] });
    mo.observe(doc.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    const mq = globalThis.matchMedia?.("(prefers-color-scheme: dark)");
    const onMq = () => notify(readTokens(doc));
    mq?.addEventListener?.("change", onMq);
    return () => { mo.disconnect(); mq?.removeEventListener?.("change", onMq); };
  });
}

const fmtNum = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 0 });
const fmt1 = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 1 });
const year = (d) => +String(d.period).slice(0, 4);
// Periodo → fecha de inicio: `AAAA`, `AAAA-MM` o `AAAA-Qn` (trimestre).
const fechaPeriodo = (p) => {
  const [y, m = "01"] = String(p).split("-");
  const mes = m.startsWith("Q") ? String((+m[1] - 1) * 3 + 1).padStart(2, "0") : m;
  return new Date(`${y}-${mes}-01T00:00:00`);
};
const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
  "noviembre", "diciembre"];
const textoPeriodo = (p) => {
  const [y, m] = String(p).split("-");
  if (!m) return y;
  return m.startsWith("Q") ? `${["primer", "segundo", "tercer", "cuarto"][+m[1] - 1]} trimestre de ${y}`
    : `${MESES[+m - 1]} de ${y}`;
};

export function createCharts({ Plot, document: doc = globalThis.document }) {
  const el = (tag, attrs = {}, children = []) => {
    const node = doc.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "text") node.textContent = v;
      else if (k === "style") node.setAttribute("style", v);
      else node.setAttribute(k, v);
    }
    for (const c of [].concat(children)) if (c != null) node.append(c);
    return node;
  };

  function legend(items) {
    return el("div", { class: "obs-legend", role: "list" }, items.map((it) =>
      el("span", { role: "listitem" }, [
        it.kind === "band"
          ? el("i", { class: "obs-key-band", style: `background:${it.color}` })
          : el("i", { class: "obs-key-line",
            style: `border-color:${it.color}${it.kind === "dash" ? ";border-top-style:dashed" : ""}` }),
        it.label,
      ])));
  }

  function baseStyle(t) {
    return { fontFamily: t.font, fontSize: "12px", color: t.ink2, background: "transparent",
      overflow: "visible" };
  }

  // Gráfica 1.1 · Serie de un país foco dentro de la distribución de su grupo.
  function serieDistribucion(data, { tokens: t = DEFAULT_TOKENS, width = 720, unidad = "" } = {}) {
    const foco = data.paises.filter((d) => d.geo_id === data.foco);
    const contexto = data.paises.filter((d) => d.geo_id !== data.foco);
    const dist = data.distribucion.map((d) => ({ ...d, year: year(d) }));
    const lastFoco = foco.at(-1);
    const lastMed = dist.filter((d) => d.mediana != null).at(-1);
    const focoName = lastFoco?.nombre ?? data.foco;
    const years = data.paises.map(year);
    const [y0, y1] = [Math.min(...years), Math.max(...years)];
    // Solo eventos dentro del periodo con datos: no se extiende el eje para mostrar un evento.
    const eventos = (data.eventos ?? [])
      .map((e) => ({ ...e, year: +String(e.inicio).slice(0, 4) }))
      .filter((e) => e.year >= y0 && e.year <= y1);

    const yMax = Math.max(...data.paises.map((d) => d.value), ...dist.map((d) => d.p75 ?? 0));
    // Si las etiquetas finales quedarían encimadas, la mediana se identifica solo por la leyenda.
    const labelMedian = lastMed && lastFoco &&
      Math.abs(lastMed.mediana - lastFoco.value) > yMax * 0.06;

    const fig = Plot.plot({
      document: doc, width, height: Math.round(Math.min(440, Math.max(300, width * 0.55))),
      marginLeft: 56, marginRight: 96, marginTop: 44,
      style: baseStyle(t),
      x: { label: null, tickFormat: "d", domain: [y0, y1], ticks: Math.max(4, Math.floor(width / 110)) },
      y: { label: unidad, labelAnchor: "top", nice: true, domain: [0, yMax * 1.05],
        tickFormat: (v) => fmtNum.format(v) },
      marks: [
        Plot.gridY({ stroke: t.grid, strokeOpacity: 1 }),
        Plot.ruleY([0], { stroke: t.axis }),
        Plot.ruleX(eventos, { x: "year", stroke: t.axis, strokeWidth: 1 }),
        Plot.text(eventos, { x: "year", frameAnchor: "top", dy: -14, text: (d) => d.titulo,
          textAnchor: "start", dx: 3, fill: t.muted, fontSize: 10, lineWidth: 9 }),
        Plot.areaY(dist, { x: "year", y1: "p25", y2: "p75", fill: t.band,
          defined: (d) => d.p25 != null }),
        Plot.lineY(contexto, { x: year, y: "value", z: "geo_id", stroke: t.context,
          strokeWidth: 1 }),
        Plot.lineY(dist, { x: "year", y: "mediana", stroke: t.ink2, strokeWidth: 1.5,
          defined: (d) => d.mediana != null }),
        Plot.lineY(foco, { x: year, y: "value", stroke: t.focus, strokeWidth: 2,
          strokeLinejoin: "round", strokeLinecap: "round" }),
        Plot.dot(lastFoco ? [lastFoco] : [], { x: year, y: "value", r: 4, fill: t.focus,
          stroke: t.surface, strokeWidth: 2 }),
        Plot.text(lastFoco ? [lastFoco] : [], { x: year, y: "value", text: () => focoName,
          dx: 9, textAnchor: "start", fill: t.ink, fontWeight: 600 }),
        Plot.text(labelMedian ? [lastMed] : [], { x: "year", y: "mediana",
          text: () => "Mediana ALC", dx: 9, textAnchor: "start", fill: t.ink2 }),
        Plot.ruleX(data.paises, Plot.pointerX({ x: year, stroke: t.axis })),
        Plot.tip(data.paises, Plot.pointer({ x: year, y: "value", fill: t.surface,
          stroke: t.axis, title: (d) => `${d.nombre} · ${d.period}\n${fmtNum.format(d.value)} ${unidad}` })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label",
      `Serie anual de ${focoName} con la mediana y el rango intercuartil de ${data.grupo_nombre ?? "su grupo"}.` +
      (lastFoco ? ` Último dato de ${focoName}: ${fmtNum.format(lastFoco.value)} (${lastFoco.period}).` : ""));
    return el("div", {}, [
      legend([
        { label: focoName, color: t.focus },
        { label: "Mediana de ALC", color: t.ink2 },
        { label: "50 % central de ALC (p25–p75)", color: t.band, kind: "band" },
        { label: "Países de ALC con más de 10 M hab.", color: t.context },
      ]),
      fig,
    ]);
  }

  // Gráfica 1.2 · Small multiples: foco como referencia en cada panel.
  function multiplesReferencia(data, { tokens: t = DEFAULT_TOKENS, width = 720, unidad = "" } = {}) {
    const byGeo = d3group(data.relativo, (d) => d.geo_id);
    const foco = byGeo.get(data.foco) ?? [];
    const focoName = foco[0]?.nombre ?? data.foco;
    const yMax = Math.max(100, ...data.relativo.map((d) => d.value));
    const cols = Math.max(1, Math.floor(width / 230));
    const panelW = Math.floor((width - (cols - 1) * 20) / cols);
    const panels = [...byGeo.entries()]
      .filter(([g]) => g !== data.foco && data.paneles.includes(g))
      .sort((a, b) => a[1][0].nombre.localeCompare(b[1][0].nombre, "es"))
      .map(([, rows]) => {
        const last = rows.at(-1);
        const p = Plot.plot({
          document: doc, width: panelW, height: 150, marginLeft: 32, marginRight: 8,
          marginTop: 8, marginBottom: 22, style: baseStyle(t),
          x: { label: null, tickFormat: "d", ticks: 3 },
          y: { label: null, domain: [0, yMax], ticks: [0, 50, 100] },
          marks: [
            Plot.gridY([0, 50, 100], { stroke: t.grid, strokeOpacity: 1 }),
            Plot.lineY(foco, { x: year, y: "value", stroke: t.focus, strokeWidth: 2 }),
            Plot.lineY(rows, { x: year, y: "value", stroke: t.compare, strokeWidth: 2 }),
            Plot.dot([last], { x: year, y: "value", r: 4, fill: t.compare, stroke: t.surface,
              strokeWidth: 2 }),
            Plot.tip([...rows, ...foco], Plot.pointerX({ x: year, y: "value", fill: t.surface,
              stroke: t.axis, title: (d) => `${d.nombre} · ${d.period}: ${fmt1.format(d.value)} ${unidad}` })),
          ],
        });
        p.setAttribute("role", "img");
        p.setAttribute("aria-label", `${last.nombre}: ${fmt1.format(last.value)} ${unidad} en ${last.period}; ${focoName} como referencia.`);
        return el("div", {}, [
          el("p", { class: "obs-panel-title", text: last.nombre }),
          el("p", { class: "obs-sub", style: "margin:0;font-size:.8rem",
            text: `${fmt1.format(last.value)} en ${last.period}` }),
          p,
        ]);
      });
    return el("div", {}, [
      legend([
        { label: `${focoName} (referencia en cada panel)`, color: t.focus },
        { label: "País del panel", color: t.compare },
      ]),
      el("div", { class: "obs-grid-multiples" }, panels),
    ]);
  }

  // Pie de fuente + panel de procedencia ("¿De dónde viene esto?").
  function procedencia(prov, { csv = [] } = {}) {
    const citas = prov.citas ?? [];
    const fuentes = [...new Set(prov.series.map((s) => `${s.source}, ${s.dataset}`))].join("; ");
    const vints = [...new Set(prov.series.map((s) => s.vintage))].sort();
    const vint = vints.length > 1 ? `${vints.length} versiones de datos; la más reciente, ${vints.at(-1)}`
      : `vintage ${vints[0]}`;
    const items = prov.series.map((s) => el("li", {}, [
      el("code", { text: s.series_id }), ` · vintage ${s.vintage} · consultado ${s.retrieved_at}`,
      s.source_declared_version ? ` · versión declarada por la fuente: ${s.source_declared_version}` : "",
      ` · validación: ${s.validation_status}`,
      el("br"), "SHA-256 del crudo: ", el("code", { text: s.raw_content_sha256 }),
      s.raw_files_compartidos ? el("div", { text: "La fuente no separa los archivos por serie; esta versión consta de:" }) : "",
      el("ul", {}, [
        ...s.raw_files.slice(0, 6).map((f) => el("li", {}, [el("code", { text: `${f.name}` }), ` ← ${f.url}`])),
        s.raw_files.length > 6 ? el("li", { text: `y ${s.raw_files.length - 6} archivos más (lista completa en provenance.json)` }) : "",
      ]),
      ...(s.known_breaks ?? []).map((b) => el("div", { text: `Ruptura conocida (${b.fecha}): ${b.descripcion}` })),
    ]));
    const transf = prov.transformations.map((tr) =>
      el("li", {}, [el("code", { text: tr.transform }), ` ${JSON.stringify(tr.params)}`]));
    const grupos = Object.entries(prov.groups).map(([g, m]) =>
      el("li", {}, [el("code", { text: g }), ` (${m.length}): ${m.join(", ")}`]));
    return el("div", {}, [
      el("p", { class: "obs-source" }, [
        prov.series.length ? `Fuente: ${fuentes} (${vint}). Licencia: ${prov.licenses.join(", ")}. ` : "",
        ...citas.flatMap((c) => ["Cifras citadas de ", el("a", { href: c.url, text: c.fuente }), ` (consultado: ${c.consultado}). `]),
        ...csv.flatMap(([name, href], i) => [i ? " · " : "Datos: ", el("a", { href, text: name })]),
      ]),
      el("details", {}, [
        el("summary", { text: "Fuente y método: ¿de dónde viene esta gráfica?" }),
        el("p", {}, [el("strong", { text: "Pregunta: " }), prov.question]),
        prov.indicators.length ? el("p", { text: "Indicadores:" }) : null,
        el("ul", {}, prov.indicators.map((i) => el("li", {}, [el("code", { text: i.id }), ` — ${i.nombre} (${i.unidad})`]))),
        transf.length ? el("p", { text: "Transformaciones:" }) : null,
        transf.length ? el("ul", {}, transf) : null,
        grupos.length ? el("p", { text: "Grupos usados:" }) : null,
        grupos.length ? el("ul", {}, grupos) : null,
        items.length ? el("p", { text: "Cadena hasta los datos originales:" }) : null,
        el("ul", {}, items),
        citas.length ? el("p", { text: "Cifras citadas (copiadas de la fuente y revisadas a mano):" }) : null,
        el("ul", {}, citas.map((c) => el("li", {}, [`${c.referencia} Archivo: `, el("code", { text: c.archivo })]))),
        el("p", { text: `Construido: ${prov.built_at} · commit ${prov.git_sha ?? "—"}` }),
      ]),
    ]);
  }

  function advertencias(prov) {
    return el("div", { class: "obs-caveats" }, [
      el("p", {}, [el("span", { class: "obs-tag", text: "ADVERTENCIAS" }), "Qué no podemos concluir:"]),
      el("ul", {}, prov.caveats.map((c) => el("li", { text: c }))),
    ]);
  }


  // Gráfica de abanico: serie observada (continua) + proyección (mediana discontinua) con
  // intervalos de predicción del 80 % y 95 %. Codificación de prospectiva del sistema visual.
  function abanico(data, { tokens: t = DEFAULT_TOKENS, width = 720, unidad = "", nombre = "" } = {}) {
    const obs = data.observado.map((d) => ({ ...d, year: year(d) }));
    const proj = data.proyeccion.map((d) => ({ ...d, year: year(d) }));
    const lastObs = obs.at(-1);
    // La mediana parte del último dato observado para que la línea sea continua visualmente.
    const med = lastObs ? [{ year: lastObs.year, mediana: lastObs.value }, ...proj] : proj;
    const yMax = Math.max(...obs.map((d) => d.value), ...proj.map((d) => d.u95 ?? d.mediana));
    const minimo = data.minimo;
    const fig = Plot.plot({
      document: doc, width, height: Math.round(Math.min(420, Math.max(280, width * 0.5))),
      marginLeft: 48, marginRight: 24, marginTop: 30,
      style: baseStyle(t),
      x: { label: null, tickFormat: "d", ticks: Math.max(4, Math.floor(width / 100)) },
      y: { label: unidad, labelAnchor: "top", domain: [0, yMax * 1.05], nice: true },
      marks: [
        Plot.gridY({ stroke: t.grid, strokeOpacity: 1 }),
        Plot.ruleY([0], { stroke: t.axis }),
        Plot.areaY(proj, { x: "year", y1: "l95", y2: "u95", fill: t.focus, fillOpacity: 0.10 }),
        Plot.areaY(proj, { x: "year", y1: "l80", y2: "u80", fill: t.focus, fillOpacity: 0.18 }),
        Plot.ruleX(lastObs ? [lastObs] : [], { x: "year", stroke: t.axis, strokeDasharray: "2,3" }),
        Plot.text(lastObs ? [lastObs] : [], { x: "year", frameAnchor: "top", dy: -16, dx: 4,
          textAnchor: "start", fill: t.muted, fontSize: 10, text: () => "Proyección ONU →" }),
        Plot.lineY(obs, { x: "year", y: "value", stroke: t.focus, strokeWidth: 2 }),
        Plot.lineY(med, { x: "year", y: "mediana", stroke: t.focus, strokeWidth: 2,
          strokeDasharray: "5,4" }),
        // Tramo del mínimo (puede abarcar varios años): segmento horizontal + etiqueta.
        Plot.ruleY(minimo ? [minimo] : [], { y: "value", x1: (d) => +d.desde, x2: (d) => +d.hasta,
          stroke: t.ink, strokeWidth: 3 }),
        Plot.text(minimo ? [minimo] : [], { x: (d) => (+d.desde + +d.hasta) / 2, y: "value", dy: 14,
          fill: t.ink2, fontSize: 11,
          text: (d) => `Mínimo${d.es_proyeccion ? " proyectado" : ""}: ${fmt1.format(d.value)}` +
            (d.desde === d.hasta ? ` (${d.desde})` : ` (${d.desde}–${d.hasta})`) }),
        Plot.ruleX([...obs, ...proj], Plot.pointerX({ x: "year", stroke: t.axis })),
        Plot.tip([...obs, ...proj], Plot.pointerX({ x: "year", y: (d) => d.value ?? d.mediana,
          fill: t.surface, stroke: t.axis,
          title: (d) => d.value != null
            ? `${d.period} (estimación): ${fmt1.format(d.value)}`
            : `${d.period} (proyección)\nMediana: ${fmt1.format(d.mediana)}\n80 %: ${fmt1.format(d.l80)}–${fmt1.format(d.u80)}\n95 %: ${fmt1.format(d.l95)}–${fmt1.format(d.u95)}` })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label", `${nombre}: estimaciones hasta ${lastObs?.period} y proyección de la ONU con intervalos del 80 % y 95 %.`);
    return el("div", {}, [
      legend([
        { label: "Estimación", color: t.focus },
        { label: "Proyección (mediana)", color: t.focus, kind: "dash" },
        { label: "Intervalo de predicción 80 %", color: t.focus + "2e", kind: "band" },
        { label: "Intervalo de predicción 95 %", color: t.focus + "1a", kind: "band" },
      ]),
      fig,
    ]);
  }


  // Varias series (p. ej., líneas de pobreza) cortadas en rupturas de comparabilidad: cada tramo
  // se dibuja por separado y la ruptura se anota. Colores: rampa ordinal de un tono.
  function lineasTramos(data, { tokens: t = DEFAULT_TOKENS, width = 720, unidad = "", serieKey = "linea",
                                series = [] } = {}) {
    const rows = data.pobreza.map((d) => ({ ...d, year: year(d) }));
    const colors = [t.ord1, t.ord2, t.ord3];
    const color = Object.fromEntries(series.map((s, i) => [s.key, colors[i] ?? t.ink2]));
    const label = Object.fromEntries(series.map((s) => [s.key, s.label]));
    // Etiquetas finales solo si no chocan (no se desplazan: la leyenda y el tooltip identifican el resto).
    const last = [];
    for (const d of series.map((s) => rows.filter((r) => r[serieKey] === s.key).at(-1)).filter(Boolean)
      .sort((a, b) => b.value - a.value)) {
      if (last.every((l) => Math.abs(l.value - d.value) >= 7)) last.push(d);
    }
    const rupt = (data.rupturas ?? []).map((p) => ({ year: +p }));
    const fig = Plot.plot({
      document: doc, width, height: Math.round(Math.min(400, Math.max(280, width * 0.5))),
      marginLeft: 44, marginRight: 110, marginTop: 30, style: baseStyle(t),
      x: { label: null, tickFormat: "d", ticks: Math.max(4, Math.floor(width / 110)) },
      y: { label: unidad, labelAnchor: "top", domain: [0, 100], ticks: 5 },
      marks: [
        Plot.gridY({ stroke: t.grid, strokeOpacity: 1, ticks: 5 }),
        Plot.ruleY([0], { stroke: t.axis }),
        // La ruptura se ubica entre el último año del tramo anterior y el primero del nuevo.
        Plot.ruleX(rupt, { x: (d) => d.year - 1, stroke: t.axis, strokeDasharray: "3,3" }),
        Plot.text(rupt, { x: (d) => d.year - 1, frameAnchor: "top", dy: -16, textAnchor: "middle",
          fill: t.muted, fontSize: 10, text: () => "Cambio de encuesta" }),
        Plot.lineY(rows, { x: "year", y: "value", z: (d) => `${d[serieKey]}-${d.tramo}`,
          stroke: (d) => color[d[serieKey]], strokeWidth: 2 }),
        Plot.dot(rows, { x: "year", y: "value", r: 3, fill: (d) => color[d[serieKey]],
          stroke: t.surface, strokeWidth: 1.5 }),
        Plot.text(last, { x: "year", y: "value", dx: 8, textAnchor: "start", fill: t.ink,
          text: (d) => `${label[d[serieKey]]}: ${fmt1.format(d.value)} %` }),
        Plot.tip(rows, Plot.pointer({ x: "year", y: "value", fill: t.surface, stroke: t.axis,
          title: (d) => `${d.period} · ${label[d[serieKey]]}\n${fmt1.format(d.value)} % de la población` +
            (d.obs_status === "B" ? "\nInicio de un nuevo tramo comparable" : "") })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label", "Porcentaje de la población bajo líneas internacionales de pobreza; " +
      "la serie se corta en los cambios de encuesta.");
    return el("div", {}, [
      legend(series.map((s) => ({ label: s.label, color: color[s.key] }))),
      fig,
    ]);
  }

  // Pesas (dumbbell): valor inicial y final por país, ordenado por el final; foco resaltado.
  // Punto final hueco = hubo cambio de encuesta o método entre ambos puntos.
  function pesas(data, { tokens: t = DEFAULT_TOKENS, width = 720, unidad = "",
                         descripcion = "Índice de Gini por país alrededor de 2000 y en el dato más reciente.",
                         etiquetas = { inicio: "Alrededor de 2000", fin: "Dato más reciente",
                                       ruptura: "Dato más reciente, con cambio de encuesta en el periodo" } } = {}) {
    const rows = data.filas ?? data.gini;
    // Margen izquierdo según la etiqueta más larga (nombres de regiones o países con "(urbano)").
    const maxLabel = Math.max(...rows.map((d) => d.nombre.length + (d.cobertura === "urbano" ? 10 : 0)));
    const fig = Plot.plot({
      document: doc, width, height: 26 * rows.length + 60,
      marginLeft: Math.min(width * 0.45, Math.max(150, maxLabel * 6.6 + 12)), marginRight: 30,
      marginTop: 30, marginBottom: 44, style: baseStyle(t),
      x: { label: unidad, labelAnchor: "right", nice: true, grid: true },
      y: { label: null, domain: rows.map((d) => d.nombre + (d.cobertura === "urbano" ? " (urbano)" : "")) },
      marks: [
        Plot.gridX({ stroke: t.grid, strokeOpacity: 1 }),
        Plot.link(rows, { x1: "inicio", x2: "fin", y1: (d) => d.nombre + (d.cobertura === "urbano" ? " (urbano)" : ""),
          y2: (d) => d.nombre + (d.cobertura === "urbano" ? " (urbano)" : ""),
          stroke: (d) => (d.geo_id === data.foco ? t.focus : t.context), strokeWidth: 2 }),
        Plot.dot(rows, { x: "inicio", y: (d) => d.nombre + (d.cobertura === "urbano" ? " (urbano)" : ""),
          r: 4, fill: (d) => (d.geo_id === data.foco ? t.focus : t.ink2), stroke: t.surface, strokeWidth: 2 }),
        Plot.dot(rows, { x: "fin", y: (d) => d.nombre + (d.cobertura === "urbano" ? " (urbano)" : ""),
          r: 5, fill: (d) => (d.ruptura ? t.surface : (d.geo_id === data.foco ? t.focus : t.ink)),
          stroke: (d) => (d.geo_id === data.foco ? t.focus : t.ink), strokeWidth: 2 }),
        Plot.tip(rows, Plot.pointerY({ x: "fin", y: (d) => d.nombre + (d.cobertura === "urbano" ? " (urbano)" : ""),
          fill: t.surface, stroke: t.axis,
          title: (d) => `${d.nombre}${d.cobertura === "urbano" ? " (solo urbano)" : ""}\n` +
            (d.anio_inicio === d.anio_fin
              ? `${d.anio_fin} · ${etiquetas.inicio}: ${fmt1.format(d.inicio)} · ${etiquetas.fin}: ${fmt1.format(d.fin)}`
              : `${d.anio_inicio}: ${fmt1.format(d.inicio)} → ${d.anio_fin}: ${fmt1.format(d.fin)}`) +
            (d.ruptura ? "\nHubo cambio de encuesta o método entre ambos años" : "") })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label", descripcion);
    const key = (filled, label) => el("span", {}, [
      el("i", { style: `display:inline-block;width:10px;height:10px;border-radius:50%;border:2px solid ${t.ink};` +
        `background:${filled ? t.ink : "transparent"}` }), label]);
    return el("div", {}, [
      el("div", { class: "obs-legend" }, [
        el("span", {}, [el("i", { style: `display:inline-block;width:8px;height:8px;border-radius:50%;background:${t.ink2}` }), etiquetas.inicio]),
        key(true, etiquetas.fin),
        rows.some((d) => d.ruptura) ? key(false, etiquetas.ruptura) : null,
        el("span", {}, [el("i", { class: "obs-key-line", style: `border-color:${t.focus}` }), data.foco === "MEX" ? "México" : data.foco]),
      ]),
      fig,
    ]);
  }


  // Paneles por definición: misma escala vertical, una medida por panel, intervalo de confianza
  // como barra vertical cuando existe. Para mostrar que una cifra depende de su definición.
  function panelesDefiniciones(data, { tokens: t = DEFAULT_TOKENS, width = 720, unidad = "" } = {}) {
    const rows = data.medidas.map((d) => ({ ...d, year: year(d) }));
    const yMax = Math.max(...rows.map((d) => d.hi ?? d.value));
    const cols = width >= 900 ? data.orden.length : width >= 480 ? 2 : 1;
    const panelW = Math.floor((width - (cols - 1) * 20) / cols);
    const panels = data.orden.map((key) => {
      const r = rows.filter((d) => d.medida === key);
      const last = r.at(-1);
      const p = Plot.plot({
        document: doc, width: panelW, height: 220, marginLeft: 36, marginRight: 46, marginTop: 12,
        marginBottom: 24, style: baseStyle(t),
        x: { label: null, tickFormat: "d", domain: [r[0].year - 0.5, last.year + 0.5],
          ticks: r.map((d) => d.year).filter((_, i, a) => i % 2 === 0 || i === a.length - 1) },
        y: { label: null, domain: [0, Math.ceil(yMax / 10) * 10], ticks: 4 },
        marks: [
          Plot.gridY({ stroke: t.grid, strokeOpacity: 1, ticks: 4 }),
          Plot.ruleY([0], { stroke: t.axis }),
          Plot.ruleX(r.filter((d) => d.lo != null), { x: "year", y1: "lo", y2: "hi", stroke: t.focus,
            strokeWidth: 3, strokeOpacity: 0.45 }),
          Plot.lineY(r, { x: "year", y: "value", stroke: t.focus, strokeWidth: 2 }),
          Plot.dot(r, { x: "year", y: "value", r: 4, fill: t.focus, stroke: t.surface, strokeWidth: 2 }),
          Plot.text([last], { x: "year", y: "value", dx: 8, textAnchor: "start", fill: t.ink, fontWeight: 600,
            text: (d) => `${fmt1.format(d.value)} %` }),
          Plot.tip(r, Plot.pointerX({ x: "year", y: "value", fill: t.surface, stroke: t.axis,
            title: (d) => `${d.titulo} · ${d.period}\n${fmt1.format(d.value)} % de la población` +
              (d.lo != null ? `\nIntervalo de confianza 95 %: ${fmt1.format(d.lo)}–${fmt1.format(d.hi)}` : "") })),
        ],
      });
      p.setAttribute("role", "img");
      p.setAttribute("aria-label", `${r[0].titulo}: ${fmt1.format(last.value)} % en ${last.period}.`);
      // Encabezado de altura fija: las gráficas quedan alineadas aunque los títulos difieran.
      return el("div", {}, [
        el("div", { style: "min-height:5.4em" }, [
          el("p", { class: "obs-panel-title", text: r[0].titulo }),
          el("p", { class: "obs-sub", style: "margin:0 0 .3rem;font-size:.8rem", text: r[0].definicion }),
        ]),
        p,
      ]);
    });
    return el("div", {}, [
      el("p", { class: "obs-sub", style: "font-size:.85rem", text: `${unidad} · misma escala en todos los paneles` }),
      el("div", { class: "obs-grid-multiples", style: `grid-template-columns:repeat(${cols}, 1fr)` }, panels),
    ]);
  }


  // Dos fuentes del mismo concepto (p. ej., encuesta vs cuentas distributivas). Tramos cortados en
  // rupturas; valores imputados (obs_status I) con línea punteada, conectada al último dato medido.
  function dosFuentes(data, { tokens: t = DEFAULT_TOKENS, width = 720, unidad = "", fuentes = [] } = {}) {
    const rows = data.serie.map((d) => ({ ...d, year: year(d) }));
    const colors = [t.compare, t.focus];
    const color = Object.fromEntries(fuentes.map((f, i) => [f.key, colors[i] ?? t.ink2]));
    const label = Object.fromEntries(fuentes.map((f) => [f.key, f.label]));
    const medidos = rows.filter((d) => d.obs_status !== "I");
    // Tramos imputados: cada corrida de I más el punto medido adyacente (para no dejar huecos).
    const imputados = [];
    for (const f of fuentes) {
      const r = rows.filter((d) => d.fuente === f.key);
      r.forEach((d, i) => {
        if (d.obs_status !== "I") return;
        const prev = r[i - 1], next = r[i + 1];
        const seg = `${f.key}-imp-${i}`;
        if (prev) imputados.push({ ...prev, seg });
        imputados.push({ ...d, seg });
        if (next) imputados.push({ ...next, seg });
      });
    }
    const last = fuentes.map((f) => rows.filter((d) => d.fuente === f.key).at(-1)).filter(Boolean);
    const rupt = (data.rupturas ?? []).map((p) => ({ year: +p }));
    const fig = Plot.plot({
      document: doc, width, height: Math.round(Math.min(400, Math.max(280, width * 0.5))),
      marginLeft: 44, marginRight: 150, marginTop: 30, style: baseStyle(t),
      x: { label: null, tickFormat: "d", ticks: Math.max(4, Math.floor(width / 110)) },
      y: { label: unidad, labelAnchor: "top", domain: [0, 100], ticks: 5 },
      marks: [
        Plot.gridY({ stroke: t.grid, strokeOpacity: 1, ticks: 5 }),
        Plot.ruleY([0], { stroke: t.axis }),
        Plot.ruleX(rupt, { x: (d) => d.year - 1, stroke: t.axis, strokeDasharray: "3,3" }),
        Plot.text(rupt, { x: (d) => d.year - 1, frameAnchor: "top", dy: -16, textAnchor: "middle",
          fill: t.muted, fontSize: 10, text: () => "Cambio de encuesta" }),
        Plot.lineY(imputados, { x: "year", y: "value", z: "seg", stroke: (d) => color[d.fuente],
          strokeWidth: 1.5, strokeDasharray: "2,3" }),
        Plot.lineY(medidos, { x: "year", y: "value", z: (d) => `${d.fuente}-${d.tramo}`,
          stroke: (d) => color[d.fuente], strokeWidth: 2 }),
        Plot.dot(rows.filter((d) => d.fuente === "encuesta"), { x: "year", y: "value", r: 3,
          fill: (d) => color[d.fuente], stroke: t.surface, strokeWidth: 1.5 }),
        Plot.text(last, { x: "year", y: "value", dx: 8, textAnchor: "start", fill: t.ink, lineWidth: 12,
          text: (d) => `${label[d.fuente]}: ${fmt1.format(d.value)} %` }),
        Plot.tip(rows, Plot.pointer({ x: "year", y: "value", fill: t.surface, stroke: t.axis,
          title: (d) => `${label[d.fuente]} · ${d.period}\n${fmt1.format(d.value)} %` +
            (d.obs_status === "I" ? "\nImputado por la fuente (no es una medición)" : "") +
            (d.obs_status === "B" ? "\nInicio de un nuevo tramo comparable" : "") })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label", fuentes.map((f) => label[f.key]).join(" frente a ") + ".");
    return el("div", {}, [
      el("div", { class: "obs-legend" }, [
        ...fuentes.map((f) => el("span", {}, [el("i", { class: "obs-key-line", style: `border-color:${color[f.key]}` }), f.label])),
        el("span", {}, [el("i", { class: "obs-key-line", style: `border-color:${t.ink2};border-top-style:dotted` }), "Imputado por la fuente"]),
      ]),
      fig,
    ]);
  }


  // Serie nacional larga con cifras preliminares: línea sólida para datos definitivos, tramo
  // punteado y punto hueco para el último dato preliminar (obs_status P). Eje desde cero.
  function seriePreliminar(data, { tokens: t = DEFAULT_TOKENS, width = 720, unidad = "", nombre = "",
                                   fuentes = {} } = {}) {
    const rows = data.serie.map((d) => ({ ...d, year: year(d) }));
    const firmes = rows.filter((d) => d.obs_status !== "P");
    const prelim = rows.filter((d) => d.obs_status === "P");
    const puente = prelim.length ? [firmes.at(-1), ...prelim].filter(Boolean) : [];
    const lastFirme = firmes.at(-1);
    const yMax = Math.max(...rows.map((d) => d.value));
    const fmtConteo = (d) => (d.conteo != null ? `\n${fmtNum.format(d.conteo)} defunciones registradas` : "");
    const fig = Plot.plot({
      document: doc, width, height: Math.round(Math.min(400, Math.max(280, width * 0.5))),
      marginLeft: 44, marginRight: 170, marginTop: 30, style: baseStyle(t),
      x: { label: null, tickFormat: "d", ticks: Math.max(4, Math.floor(width / 110)) },
      y: { label: unidad, labelAnchor: "top", domain: [0, yMax * 1.1], nice: true },
      marks: [
        Plot.gridY({ stroke: t.grid, strokeOpacity: 1 }),
        Plot.ruleY([0], { stroke: t.axis }),
        Plot.lineY(firmes, { x: "year", y: "value", stroke: t.focus, strokeWidth: 2 }),
        Plot.lineY(puente, { x: "year", y: "value", stroke: t.focus, strokeWidth: 2, strokeDasharray: "3,3" }),
        Plot.dot(lastFirme ? [lastFirme] : [], { x: "year", y: "value", r: 4, fill: t.focus,
          stroke: t.surface, strokeWidth: 2 }),
        Plot.dot(prelim, { x: "year", y: "value", r: 4, fill: t.surface, stroke: t.focus, strokeWidth: 2 }),
        Plot.text(lastFirme ? [lastFirme] : [], { x: "year", y: "value", dx: 8, dy: -10, textAnchor: "start",
          fill: t.ink, text: (d) => `${d.period}: ${fmt1.format(d.value)}` }),
        Plot.text(prelim.slice(-1), { x: "year", y: "value", dx: 8, dy: 10, textAnchor: "start",
          fill: t.ink2, text: (d) => `${d.period} (preliminar): ${fmt1.format(d.value)}` }),
        Plot.ruleX(rows, Plot.pointerX({ x: "year", stroke: t.axis })),
        Plot.tip(rows, Plot.pointerX({ x: "year", y: "value", fill: t.surface, stroke: t.axis,
          title: (d) => `${nombre} · ${d.period}\n${fmt1.format(d.value)} ${unidad}` + fmtConteo(d) +
            (fuentes[d.fuente] ? `\nFuente: ${fuentes[d.fuente]}` : "") +
            (d.obs_status === "P" ? "\nCifra preliminar" : "") })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label", `${nombre}: serie anual de ${unidad}.` +
      (lastFirme ? ` Último dato definitivo: ${fmt1.format(lastFirme.value)} (${lastFirme.period}).` : "") +
      (prelim.length ? ` Preliminar ${prelim.at(-1).period}: ${fmt1.format(prelim.at(-1).value)}.` : ""));
    const hueco = el("i", { style: `display:inline-block;width:10px;height:10px;border-radius:50%;` +
      `border:2px solid ${t.focus};background:transparent` });
    return el("div", {}, [
      el("div", { class: "obs-legend" }, [
        el("span", {}, [el("i", { class: "obs-key-line", style: `border-color:${t.focus}` }), nombre]),
        prelim.length ? el("span", {}, [hueco, "Cifra preliminar"]) : null,
      ]),
      fig,
    ]);
  }

  // Barras apiladas por año con el estatus actual de cada registro (foco: lo que sigue sin resolverse,
  // en la base). Años preliminares con menor opacidad.
  function barrasEstatus(data, { tokens: t = DEFAULT_TOKENS, width = 720, unidad = "personas",
                                 categorias = [] } = {}) {
    const colors = [t.focus, t.ink2, t.context];
    const color = Object.fromEntries(categorias.map((c, i) => [c.key, colors[i] ?? t.muted]));
    const label = Object.fromEntries(categorias.map((c) => [c.key, c.label]));
    const orden = categorias.map((c) => c.key);
    const prelim = new Set(data.preliminares ?? []);
    const rows = data.estatus.map((d) => ({ ...d, year: year(d) }));
    const totales = d3group(rows, (d) => d.period);
    const sexo = Object.fromEntries((data.sexo ?? []).map((d) => [d.period, d]));
    const yrs = rows.map((d) => d.year);
    const fig = Plot.plot({
      document: doc, width, height: Math.round(Math.min(420, Math.max(300, width * 0.52))),
      marginLeft: 56, marginRight: 16, marginTop: 30, style: baseStyle(t),
      x: { label: null, type: "band", tickFormat: (y) => (y % 5 === 0 ? String(y) : ""), padding: 0.15 },
      y: { label: unidad, labelAnchor: "top", nice: true, tickFormat: (v) => fmtNum.format(v) },
      color: { domain: orden, range: orden.map((k) => color[k]) },
      marks: [
        Plot.gridY({ stroke: t.grid, strokeOpacity: 1 }),
        Plot.barY(rows, { x: "year", y: "value", fill: "estatus", order: orden,
          fillOpacity: (d) => (prelim.has(d.period) ? 0.55 : 1) }),
        Plot.ruleY([0], { stroke: t.axis }),
        Plot.tip(rows, Plot.pointerX({ x: "year", y: "value", fill: t.surface, stroke: t.axis,
          channels: { estatus: "estatus" },
          title: (d) => {
            const g = totales.get(d.period) ?? [];
            const tot = g.reduce((a, r) => a + r.value, 0);
            const sx = sexo[d.period];
            return `${d.period}${prelim.has(d.period) ? " (preliminar)" : ""} · ${fmtNum.format(tot)} reportadas\n` +
              orden.map((k) => { const r = g.find((x) => x.estatus === k);
                return `${label[k]}: ${fmtNum.format(r?.value ?? 0)}`; }).join("\n") +
              (sx ? `\nSiguen desaparecidas: ${fmtNum.format(sx.mujeres)} mujeres, ${fmtNum.format(sx.hombres)} hombres` : "");
          } })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label", `Personas reportadas como desaparecidas por año de desaparición, ` +
      `${Math.min(...yrs)}–${Math.max(...yrs)}, según su estatus en la fecha de consulta (${data.corte}).`);
    return el("div", {}, [
      legend(categorias.map((c) => ({ label: c.label, color: color[c.key], kind: "band" }))),
      fig,
    ]);
  }

  // Varias series de nivel (conteos) con etiqueta final, tramo punteado y punto hueco para
  // cifras preliminares. Cada serie declara su color con un token (focus, compare, ink2...).
  function lineasSeries(data, { tokens: t = DEFAULT_TOKENS, width = 720, unidad = "", series = [],
    millones = false, preliminar = "Cifra preliminar", leyendaHueco = "Cifra preliminar",
    cortoPendiente = null, decimales = 0 } = {}) {
    const fd = new Intl.NumberFormat("es-MX", { minimumFractionDigits: decimales, maximumFractionDigits: decimales });
    const fmtV = (v) => (millones ? fmt2.format(v / 1e6) : fd.format(v));
    const color = Object.fromEntries(series.map((s) => [s.key, t[s.color] ?? s.color]));
    const label = Object.fromEntries(series.map((s) => [s.key, s.label]));
    const corto = Object.fromEntries(series.map((s) => [s.key, s.corto ?? s.label]));
    const rows = data.serie.filter((d) => label[d.serie]).map((d) => ({ ...d, year: year(d) }));
    // Punteado y punto hueco: lo que no es definitivo (P, preliminar o incompleto; F, proyección).
    const PENDIENTE = { P: preliminar, F: "Proyección" };
    const firmes = rows.filter((d) => !PENDIENTE[d.obs_status]);
    const prelim = rows.filter((d) => PENDIENTE[d.obs_status]);
    const puentes = series.flatMap((s) => {
      const p = prelim.filter((d) => d.serie === s.key);
      const f = firmes.filter((d) => d.serie === s.key).at(-1);
      return p.length && f ? [f, ...p].map((d) => ({ ...d, seg: s.key })) : [];
    });
    const ult = series.map((s) => rows.filter((d) => d.serie === s.key).at(-1)).filter(Boolean)
      .sort((a, b) => b.value - a.value);
    const yMax = Math.max(...rows.map((d) => d.value));
    // Etiquetas finales solo si no se enciman (separación mínima: 7 % del eje).
    const etiquetas = [];
    for (const d of ult) if (etiquetas.every((e) => Math.abs(e.value - d.value) > yMax * 0.09)) etiquetas.push(d);
    const fig = Plot.plot({
      document: doc, width, height: Math.round(Math.min(400, Math.max(280, width * 0.5))),
      marginLeft: 56, marginRight: 140, marginTop: 30, style: baseStyle(t),
      x: { label: null, tickFormat: "d", ticks: Math.max(4, Math.floor(width / 110)) },
      y: { label: unidad, labelAnchor: "top", domain: [0, yMax * 1.08], nice: true,
        tickFormat: (v) => (millones ? fmt1.format(v / 1e6) : fmtNum.format(v)) },
      marks: [
        Plot.gridY({ stroke: t.grid, strokeOpacity: 1 }),
        Plot.ruleY([0], { stroke: t.axis }),
        Plot.lineY(firmes, { x: "year", y: "value", z: "serie", stroke: (d) => color[d.serie], strokeWidth: 2 }),
        Plot.lineY(puentes, { x: "year", y: "value", z: "seg", stroke: (d) => color[d.serie], strokeWidth: 2,
          strokeDasharray: "3,3" }),
        Plot.dot(firmes, { x: "year", y: "value", r: 3, fill: (d) => color[d.serie], stroke: t.surface,
          strokeWidth: 1.5 }),
        Plot.dot(prelim, { x: "year", y: "value", r: 4, fill: t.surface, stroke: (d) => color[d.serie],
          strokeWidth: 2 }),
        Plot.text(etiquetas, { x: "year", y: "value", dx: 8, textAnchor: "start", fill: t.ink,
          text: (d) => `${corto[d.serie]}: ${fmtV(d.value)}` +
            (cortoPendiente?.[d.obs_status] ? `\n(${cortoPendiente[d.obs_status]})` : "") }),
        Plot.tip(rows, Plot.pointer({ x: "year", y: "value", fill: t.surface, stroke: t.axis,
          title: (d) => `${label[d.serie]} · ${d.period}\n${fd.format(d.value)} ${millones ? "" : unidad}`.trimEnd() +
            (PENDIENTE[d.obs_status] ? `\n${PENDIENTE[d.obs_status]}` : "") })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label", series.map((s) => s.label).join(", ") + `: serie anual (${unidad}).`);
    const hueco = el("i", { style: `display:inline-block;width:10px;height:10px;border-radius:50%;` +
      `border:2px solid ${t.ink2};background:transparent` });
    return el("div", {}, [
      el("div", { class: "obs-legend" }, [
        ...series.map((s) => el("span", {}, [el("i", { class: "obs-key-line", style: `border-color:${color[s.key]}` }), s.label])),
        prelim.length ? el("span", {}, [hueco, leyendaHueco]) : null,
      ]),
      fig,
    ]);
  }

  // Un valor por unidad (p. ej., entidad), ordenado, con línea de cero. Valores negativos en
  // color de comparación, positivos en foco: la dirección importa, no se valora.
  function puntosOrdenados(rows, { tokens: t = DEFAULT_TOKENS, width = 720, x = "value", unidad = "",
                                   etiqueta = "nombre", detalle = () => "" } = {}) {
    const orden = [...rows].sort((a, b) => a[x] - b[x]);
    const fig = Plot.plot({
      document: doc, width, height: 18 * orden.length + 60, marginLeft: 210, marginRight: 30,
      marginBottom: 44, style: baseStyle(t),
      x: { label: unidad, labelAnchor: "right", nice: true, grid: true },
      y: { label: null, domain: orden.map((d) => d[etiqueta]) },
      marks: [
        Plot.ruleX([0], { stroke: t.axis }),
        Plot.link(orden, { x1: 0, x2: x, y1: etiqueta, y2: etiqueta, stroke: t.context }),
        Plot.dot(orden, { x, y: etiqueta, r: 4, fill: (d) => (d[x] < 0 ? t.compare : t.focus),
          stroke: t.surface, strokeWidth: 1.5 }),
        Plot.tip(orden, Plot.pointerY({ x, y: etiqueta, fill: t.surface, stroke: t.axis,
          title: (d) => `${d[etiqueta]}\n${fmt1.format(d[x])} ${unidad}` + detalle(d) })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label", `${unidad} por entidad, ordenado de menor a mayor.`);
    return fig;
  }

  // Dispersión entre dos variables por unidad, sin línea de ajuste (n pequeño; la asociación se
  // reporta con su intervalo en el texto). Etiquetas solo en los extremos.
  function dispersion(rows, { tokens: t = DEFAULT_TOKENS, width = 720, x, y, xLabel = "", yLabel = "",
                              etiqueta = "nombre", xType = "linear", extremos = 4 } = {}) {
    const ext = new Set([...[...rows].sort((a, b) => a[y] - b[y]).slice(0, 2),
      ...[...rows].sort((a, b) => b[y] - a[y]).slice(0, 2),
      ...[...rows].sort((a, b) => b[x] - a[x]).slice(0, extremos - 2)].map((d) => d[etiqueta]));
    const fig = Plot.plot({
      document: doc, width, height: Math.round(Math.min(420, Math.max(300, width * 0.55))),
      marginLeft: 56, marginRight: 30, marginBottom: 44, style: baseStyle(t),
      x: { label: xLabel, type: xType, labelAnchor: "right", nice: true, grid: true },
      y: { label: yLabel, labelAnchor: "top", nice: true, grid: true },
      marks: [
        Plot.ruleY([0], { stroke: t.axis }),
        Plot.dot(rows, { x, y, r: 5, fill: t.focus, fillOpacity: 0.8, stroke: t.surface, strokeWidth: 1.5 }),
        Plot.text(rows.filter((d) => ext.has(d[etiqueta])), { x, y, text: etiqueta, dy: -10, fill: t.ink2,
          fontSize: 10 }),
        Plot.tip(rows, Plot.pointer({ x, y, fill: t.surface, stroke: t.axis,
          title: (d) => `${d[etiqueta]}\n${xLabel}: ${fmt1.format(d[x])}\n${yLabel}: ${fmt1.format(d[y])}` })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label", `Dispersión por entidad: ${xLabel} frente a ${yLabel}.`);
    return fig;
  }

  // Series mensuales con rupturas metodológicas marcadas (línea vertical punteada). Las series
  // se cortan en la ruptura (no se une el último mes anterior con el primero posterior).
  // `referencia` ({valor, texto}) dibuja una línea guía y `banda` ({desde, hasta, texto}), un tramo sombreado; `dominio` fija el eje cuando el cero no significa nada;
  // las series con `corto` llevan su último valor escrito al final de la línea.
  function serieMensual(data, { tokens: t = DEFAULT_TOKENS, width = 720, unidad = "", series = [], decimales = 0,
                                referencia = null, banda = null, dominio = null } = {}) {
    const fv = new Intl.NumberFormat("es-MX", { minimumFractionDigits: decimales, maximumFractionDigits: decimales });
    const color = Object.fromEntries(series.map((s) => [s.key, t[s.color] ?? s.color]));
    const label = Object.fromEntries(series.map((s) => [s.key, s.label]));
    const dash = Object.fromEntries(series.map((s) => [s.key, s.dash ? "4,3" : null]));
    const fecha = (p) => new Date(`${p}-01T00:00:00`);
    const rupt = (data.rupturas ?? []).map((p) => ({ x: fecha(p) }));
    const corte = (p) => (data.rupturas ?? []).filter((r) => p >= r).length;
    const rows = data.serie.filter((d) => label[d.serie])
      .map((d) => ({ ...d, x: fecha(d.period), tramo: `${d.serie}-${corte(d.period)}` }));
    const finales = series.filter((s) => s.corto)
      .map((s) => ({ ...rows.filter((d) => d.serie === s.key).at(-1), corto: s.corto }));
    const fig = Plot.plot({
      document: doc, width, height: Math.round(Math.min(400, Math.max(280, width * 0.5))),
      marginLeft: 56, marginRight: finales.length ? 92 : 20, marginTop: 30, style: baseStyle(t),
      x: { label: null, type: "utc", ticks: Math.max(4, Math.floor(width / 110)) },
      y: { label: unidad, labelAnchor: "top", nice: true,
        domain: dominio ?? [0, Math.max(...rows.map((d) => d.value)) * 1.08],
        tickFormat: (v) => fmtNum.format(v) },
      marks: [
        Plot.gridY({ stroke: t.grid, strokeOpacity: 1 }),
        dominio ? null : Plot.ruleY([0], { stroke: t.axis }),
        banda ? Plot.rectX([banda], { x1: (d) => fecha(d.desde), x2: (d) => fecha(d.hasta), fill: t.band }) : null,
        ...(referencia ? [
          Plot.ruleY([referencia.valor], { stroke: t.ink2, strokeDasharray: "4,3" }),
        ] : []),
        Plot.dot(finales, { x: "x", y: "value", r: 3.5, fill: (d) => color[d.serie], stroke: t.surface,
          strokeWidth: 1.5 }),
        Plot.text(finales, { x: "x", y: "value", dx: 8, textAnchor: "start", fill: t.ink,
          text: (d) => `${d.corto}: ${fv.format(d.value)}` }),
        Plot.ruleX(rupt, { x: "x", stroke: t.axis, strokeDasharray: "3,3" }),
        Plot.text(rupt, { x: "x", frameAnchor: "top", dy: -16, textAnchor: "end", dx: -4, fill: t.muted,
          fontSize: 10, text: () => "Nueva metodología →" }),
        ...series.map((s) => Plot.lineY(rows.filter((d) => d.serie === s.key), { x: "x", y: "value", z: "tramo",
          stroke: color[s.key], strokeWidth: s.dash ? 1.5 : 2, strokeDasharray: dash[s.key] })),
        Plot.tip(rows, Plot.pointer({ x: "x", y: "value", fill: t.surface, stroke: t.axis,
          title: (d) => `${label[d.serie]} · ${textoPeriodo(d.period)}\n${fv.format(d.value)} ${unidad}` })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label", series.map((s) => s.label).join(", ") + `: serie mensual (${unidad}).`);
    return el("div", {}, [
      el("div", { class: "obs-legend" }, series.map((s) => el("span", {}, [
        el("i", { class: "obs-key-line", style: `border-color:${color[s.key]}${s.dash ? ";border-top-style:dashed" : ""}` }),
        s.label])).concat([
        referencia ? el("span", {}, [el("i", { class: "obs-key-line",
          style: `border-color:${t.ink2};border-top-style:dashed` }), referencia.texto]) : null,
        banda ? el("span", {}, [el("i", { style: `display:inline-block;width:10px;height:14px;background:${t.band}` }),
          banda.texto]) : null,
      ])),
      fig,
    ]);
  }

  // D2 · Tarjetas de contexto histórico: último dato, fechas, línea de 10 años sobre el rango
  // histórico, percentil en su historia (color neutral: "alto" no es "malo") y cambio en 12 meses.
  function tarjetas(data, { tokens: t = DEFAULT_TOKENS, width = 720 } = {}) {
    const fmtD = (d) => new Intl.NumberFormat("es-MX", { minimumFractionDigits: d, maximumFractionDigits: d });
    const fecha = (iso) => (iso ? iso.split("-").reverse().join("/") : null);
    const cols = Math.max(1, Math.floor((width + 16) / 296));
    const w = Math.max(240, Math.floor((width - (cols - 1) * 16) / cols) - 30);
    const tarjeta = (c) => {
      const f = fmtD(c.decimales ?? 1);
      const fmtV = (v) => (v < 0 ? "−" : "") + (Math.abs(v) >= 100 && !c.anual ? fmtNum : f).format(Math.abs(v));
      // Los cambios en puntos llevan los decimales del dato; los relativos, uno.
      const fc = c.cambio_en === "%" ? fmt1 : f;
      const enUnidad = { pp: "pp", "%": "%", abs: c.unidad_cambio ?? c.unidad }[c.cambio_en];
      const plazo = !c.anual ? "12 meses" : (c.paso ?? 1) === 1 ? "un año" : `${c.paso} años`;
      const signo = (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + fc.format(Math.abs(v));
      const rows = data.lineas.filter((d) => d.tarjeta === c.id)
        .map((d) => ({ ...d, x: fechaPeriodo(d.period) }));
      const ultimo = rows.at(-1);
      const unidad = c.unidad === "%" ? " %" : "";
      const linea = Plot.plot({
        document: doc, width: w, height: 70, marginLeft: 14, marginRight: 14, marginTop: 6, marginBottom: 16,
        style: { ...baseStyle(t), fontSize: "10px" },
        x: { type: "utc", ticks: 3, tickSize: 0, label: null },
        y: { axis: null, domain: [Math.min(c.rango.min, ...rows.map((d) => d.value)),
          Math.max(c.rango.max, ...rows.map((d) => d.value))] },
        marks: [
          // Banda: rango completo de la ventana histórica (no solo de los 10 años dibujados).
          // En las anuales la línea ya es toda la historia: no hay nada más que mostrar.
          ...(c.anual ? [] : [Plot.rectY([c.rango], { x1: () => rows[0].x, x2: () => ultimo.x, y1: "min", y2: "max",
            fill: t.band })]),
          ...(c.ruptura ? [Plot.ruleX([new Date(`${c.ruptura}-01T00:00:00`)], { stroke: t.axis, strokeDasharray: "3,3" })] : []),
          Plot.lineY(rows, { x: "x", y: "value", stroke: t.focus, strokeWidth: 1.5 }),
          Plot.dot([ultimo], { x: "x", y: "value", r: 3.5, fill: t.focus, stroke: t.surface, strokeWidth: 1.5 }),
          Plot.tip(rows, Plot.pointerX({ x: "x", y: "value", fill: t.surface, stroke: t.axis,
            title: (d) => `${d.period}: ${fmtV(d.value)}${unidad}` })),
        ],
      });
      linea.setAttribute("role", "img");
      linea.setAttribute("aria-label", c.anual
        ? `${c.titulo}: dato anual de ${rows[0].period} a ${ultimo.period}.`
        : `${c.titulo}: últimos ${rows.length} ${c.periodo.includes("Q") ? "trimestres" : "meses"}; banda = rango desde ${c.rango.desde.slice(0, 4)}.`);
      const pct = c.percentil == null ? null : Plot.plot({
        document: doc, width: w, height: 30, marginLeft: 14, marginRight: 14, marginTop: 4, marginBottom: 14,
        style: { ...baseStyle(t), fontSize: "10px" },
        x: { domain: [0, 100], ticks: [0, 50, 100], tickSize: 0, label: null },
        y: { axis: null },
        marks: [
          Plot.ruleY([0], { stroke: t.grid, strokeWidth: 4 }),
          Plot.dot([c.percentil], { x: (d) => d, y: () => 0, r: 5, fill: t.ink2, stroke: t.surface, strokeWidth: 1.5 }),
        ],
      });
      pct?.setAttribute("role", "img");
      pct?.setAttribute("aria-label", `Percentil ${c.percentil} en su historia desde ${c.rango.desde.slice(0, 4)}.`);
      const cambio = c.cambio_12m == null ? `Cambio en ${plazo}: no comparable (cambio de metodología)`
        : `Cambio en ${plazo}: ${signo(c.cambio_12m)} ${enUnidad}` +
          (c.cambio_tipico == null ? "" : ` (típico: ±${fc.format(c.cambio_tipico)} ${enUnidad})`);
      return el("div", { class: "obs-tarjeta" }, [
        el("p", { class: "obs-tarjeta-titulo", text: c.titulo }),
        el("p", { class: "obs-tarjeta-valor" }, [`${fmtV(c.valor)}${unidad}`,
          el("small", { text: `${c.unidad === "%" ? "" : c.unidad + " · "}${c.periodo_texto}` })]),
        el("p", { class: "obs-tarjeta-meta",
          text: (c.actualizado_fuente ? `Actualizado por la fuente: ${fecha(c.actualizado_fuente)} · ` : "") +
            `consultado: ${fecha(c.consultado)}` }),
        linea,
        pct ? el("p", { class: "obs-tarjeta-linea",
          text: `Percentil en su historia (${c.rango.desde.slice(0, 4)}–hoy): ${c.percentil}` }) : null,
        pct,
        el("p", { class: "obs-tarjeta-linea", text: cambio }),
        c.detalle ? el("p", { class: "obs-tarjeta-linea", text: c.detalle }) : null,
        c.nota ? el("p", { class: "obs-tarjeta-nota", text: c.nota }) : null,
      ]);
    };
    return el("div", { class: "obs-tarjetas" }, data.tarjetas.map(tarjeta));
  }

  // Gráfica 2.1 · Mapa de percentiles: filas = indicadores, columnas = meses. El color separa lo inusualmente
  // bajo (ocre) de lo inusualmente alto (violeta); lo habitual queda en gris. No es un juicio de valor.
  function mapaPercentiles(data, { tokens: t = DEFAULT_TOKENS, width = 720 } = {}) {
    const clases = [
      { hasta: 10, color: t.div1, texto: "10 o menos: muy bajo" }, { hasta: 30, color: t.div2, texto: "11 a 30" },
      { hasta: 70, color: t.div3, texto: "31 a 70: habitual" }, { hasta: 90, color: t.div4, texto: "71 a 90" },
      { hasta: 100, color: t.div5, texto: "más de 90: muy alto" },
    ];
    const color = (p) => clases.find((c) => p <= c.hasta).color;
    const angosto = width < 620;
    // En teléfono la etiqueta va arriba de su franja; en escritorio, a la izquierda.
    const alto = angosto ? 12 : 16, paso = angosto ? 34 : 20, sup = angosto ? 17 : 0;
    const izq = angosto ? 2 : 272, der = 38;
    const encabezados = [];
    const pos = new Map();
    let y = 0, seccion = null;
    for (const f of data.filas) {
      if (f.seccion !== seccion) {
        y += seccion === null ? 14 : 24;
        encabezados.push({ texto: f.seccion, y });
        seccion = f.seccion;
        y += 8;
      }
      pos.set(f.id, y + sup);
      y += paso;
    }
    const total = y;
    const inicio = (p) => new Date(`${p}-01T00:00:00Z`);
    const fin = (p) => { const d = inicio(p); d.setUTCMonth(d.getUTCMonth() + 1); return d; };
    const porId = new Map(data.filas.map((f) => [f.id, f]));
    const num = (v, d) => (v < 0 ? "−" : "") + new Intl.NumberFormat("es-MX",
      { minimumFractionDigits: Math.abs(v) >= 100 ? 0 : d, maximumFractionDigits: Math.abs(v) >= 100 ? 0 : d }).format(Math.abs(v));
    const conUnidad = (f, v) => `${num(v, f.decimales)} ${f.unidad}`;
    const mesTxt = (p) => new Intl.DateTimeFormat("es-MX", { month: "short", year: "numeric", timeZone: "UTC" }).format(inicio(p));
    const celdas = data.celdas.map((d) => ({ ...d, x1: inicio(d.period), x2: fin(d.period), y1: pos.get(d.fila),
      y2: pos.get(d.fila) + alto }));
    const meses = data.celdas.map((d) => d.period).sort();
    const dominio = [inicio(meses[0]), fin(meses.at(-1))];
    const filas = data.filas.map((f) => ({ ...f, y: pos.get(f.id) + alto / 2, yEt: pos.get(f.id) - 8 }));
    const plot = Plot.plot({
      document: doc, width, height: total + 24, marginLeft: izq, marginRight: der, marginTop: 4, marginBottom: 20,
      style: baseStyle(t),
      x: { type: "utc", domain: dominio, ticks: angosto ? 5 : 10, tickSize: 0, label: null },
      y: { axis: null, domain: [0, total], range: [4, total + 4] },
      marks: [
        Plot.rect(celdas, { x1: "x1", x2: "x2", y1: "y1", y2: "y2", fill: (d) => color(d.percentil),
          insetRight: -0.25, shapeRendering: "crispEdges" }),
        Plot.text(encabezados, { text: "texto", y: "y", frameAnchor: "left", dx: 2 - izq, textAnchor: "start",
          fontWeight: 600, fill: t.ink, lineAnchor: "middle", dy: -3 }),
        Plot.text(filas, angosto
          ? { text: "etiqueta", y: "yEt", frameAnchor: "left", textAnchor: "start", fill: t.ink2 }
          : { text: "etiqueta", y: "y", frameAnchor: "left", dx: -8, textAnchor: "end", fill: t.ink2 }),
        Plot.text(filas, { text: (d) => (d.hoy == null ? "n. c." : String(d.hoy)), y: "y", frameAnchor: "right",
          dx: der - 2, textAnchor: "end", fill: t.ink, fontVariant: "tabular-nums" }),
        Plot.text(["Último"], { y: () => encabezados[0].y, frameAnchor: "right", dx: der - 2, dy: -3,
          textAnchor: "end", fill: t.muted }),
        Plot.tip(celdas, Plot.pointer({ x: (d) => new Date((+d.x1 + +d.x2) / 2), y: (d) => (d.y1 + d.y2) / 2,
          fill: t.surface, stroke: t.axis, maxRadius: 24, lineWidth: angosto ? 10 : 24, title: (d) => {
            const f = porId.get(d.fila);
            return `${f.etiqueta}\n${mesTxt(d.period)}: ${conUnidad(f, d.value)}\nPercentil ${d.percentil} (desde ${f.desde.slice(0, 4)})`;
          } })),
      ],
    });
    const lista = (fs) => (fs.length ? fs.map((f) => `${f.etiqueta.replace(/ \((.*)\)$/, ", $1")}: ${f.hoy}`).join("; ") : "ninguno");
    const altos = data.filas.filter((f) => f.hoy != null && f.hoy > 90).sort((a, b) => b.hoy - a.hoy);
    const bajos = data.filas.filter((f) => f.hoy != null && f.hoy <= 10).sort((a, b) => a.hoy - b.hoy);
    plot.setAttribute("role", "img");
    plot.setAttribute("aria-label", `Mapa de percentiles de ${data.filas.length} indicadores, de ${mesTxt(meses[0])} a ` +
      `${mesTxt(meses.at(-1))}. Muy altos en su último dato: ${lista(altos)}. Muy bajos: ${lista(bajos)}.`);
    const rotas = data.filas.filter((f) => f.ruptura);
    const celda = (tag, texto, clase) => el(tag, { text: texto, ...(clase ? { class: clase } : {}) });
    return el("div", {}, [
      el("p", { class: "obs-sub" }, [el("strong", { text: "Muy altos para su historia (percentil del último dato): " }), `${lista(altos)}.`]),
      el("p", { class: "obs-sub" }, [el("strong", { text: "Muy bajos: " }), `${lista(bajos)}.`]),
      el("div", { class: "obs-legend", role: "list" }, clases.map((c) => el("span", { role: "listitem" },
        [el("i", { class: "obs-key-cell", style: `background:${c.color}` }), c.texto]))),
      plot,
      ...rotas.map((f) => el("p", { class: "obs-source",
        text: `n. c.: no comparable. ${f.etiqueta}: la fuente cambió su metodología en ${f.ruptura}; solo se comparan ` +
          "entre sí los meses anteriores." })),
      el("details", {}, [
        el("summary", { text: "Ver el último dato de cada indicador en una tabla" }),
        el("div", { class: "obs-tabla" }, el("table", {}, [
          el("thead", {}, el("tr", {}, [celda("th", "Indicador"), celda("th", "Mes"), celda("th", "Valor", "num"),
            celda("th", "Percentil", "num"), celda("th", "Historia desde")])),
          el("tbody", {}, data.filas.map((f) => el("tr", {}, [celda("td", f.etiqueta), celda("td", f.periodo_texto),
            celda("td", conUnidad(f, f.valor), "num"), celda("td", f.hoy == null ? "no comparable" : String(f.hoy), "num"),
            celda("td", f.desde.slice(0, 4))]))),
        ])),
      ]),
    ]);
  }

  const fmt2 = new Intl.NumberFormat("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const conMargen = (v, bajo, alto) => `${fmt2.format(v)} (${fmt2.format(bajo)}–${fmt2.format(alto)})`;

  // D3 · Un panel por país o componente, índice de 0 a 1 con su banda de incertidumbre. Todos comparten escala.
  // `foco` = panel en color (null: todos son del mismo país y van en color).
  function panelesIntervalo(data, { tokens: t = DEFAULT_TOKENS, width = 720, compacto = false,
                                    referencia = null } = {}) {
    const cols = Math.max(compacto ? 2 : 1, Math.floor((width + 20) / (compacto ? 200 : 250)));
    const panelW = Math.floor((width - (cols - 1) * 20) / cols);
    const porPanel = d3group(data.series, (d) => d.panel);
    const eventos = data.eventos ?? [];
    const paneles = data.paneles.map((p) => {
      const rows = porPanel.get(p.id);
      const ultimo = rows.at(-1);
      const color = data.foco == null || p.id === data.foco ? t.focus : t.ink2;
      const plot = Plot.plot({
        document: doc, width: panelW, height: compacto ? 105 : 150, marginLeft: 26, marginRight: 8, marginTop: 8,
        marginBottom: 20, style: { ...baseStyle(t), fontSize: compacto ? "10px" : "11px" },
        x: { label: null, tickFormat: "d", ticks: [1980, 2000, 2020], tickSize: 0 },
        y: { label: null, domain: [0, 1], ticks: [0, 0.5, 1], tickSize: 0 },
        marks: [
          Plot.gridY([0, 0.5, 1], { stroke: t.grid, strokeOpacity: 1 }),
          ...eventos.map((e) => Plot.ruleX([+e.inicio], { stroke: t.axis })),
          Plot.areaY(rows, { x: year, y1: "bajo", y2: "alto", fill: color, fillOpacity: 0.2 }),
          ...(referencia ? [Plot.lineY(rows, { x: year, y: "referencia", stroke: t.muted, strokeWidth: 1.5,
            strokeDasharray: "4,3" })] : []),
          Plot.lineY(rows, { x: year, y: "value", stroke: color, strokeWidth: 1.8 }),
          Plot.dot([ultimo], { x: year, y: "value", r: 3.5, fill: color, stroke: t.surface, strokeWidth: 1.5 }),
          Plot.tip(rows, Plot.pointerX({ x: year, y: "value", fill: t.surface, stroke: t.axis,
            lineWidth: compacto ? 9 : 14,
            title: (d) => `${d.period}: ${conMargen(d.value, d.bajo, d.alto)}` +
              (referencia && d.referencia != null ? `\n${referencia}: ${fmt2.format(d.referencia)}` : "") })),
        ],
      });
      plot.setAttribute("role", "img");
      plot.setAttribute("aria-label", `${p.titulo}: ${conMargen(ultimo.value, ultimo.bajo, ultimo.alto)} en ` +
        `${ultimo.period}; ${fmt2.format(rows[0].value)} en ${rows[0].period}.`);
      plot.style.marginTop = "auto"; // las gráficas quedan alineadas aunque una nota ocupe más líneas
      return el("div", { style: "display:flex;flex-direction:column" }, [
        el("p", { class: "obs-panel-title", text: p.titulo }),
        el("p", { class: "obs-sub", style: "margin:0;font-size:.78rem",
          text: `${conMargen(ultimo.value, ultimo.bajo, ultimo.alto)} en ${ultimo.period}` }),
        p.nota ? el("p", { class: "obs-sub", style: "margin:0;font-size:.78rem", text: p.nota }) : null,
        plot,
      ]);
    });
    return el("div", {}, [
      legend([
        { label: "Estimación", color: t.focus },
        { label: "Margen de incertidumbre", color: t.band, kind: "band" },
        ...(referencia ? [{ label: referencia, color: t.muted, kind: "dash" }] : []),
      ]),
      eventos.length ? el("p", { class: "obs-source",
        text: `Líneas verticales: cambio de partido en la Presidencia (${eventos.map((e) => e.inicio).join(", ")}).` }) : null,
      el("div", { style: `display:grid;grid-template-columns:repeat(${cols},minmax(0,1fr));gap:1rem 20px` }, paneles),
    ]);
  }

  // Paneles con escala propia (unidades distintas): se compara la forma, no la altura. Marca el máximo de cada serie y
  // deja el hueco donde falta un trimestre. Todos comparten el eje del tiempo.
  function panelesPropios(data, { tokens: t = DEFAULT_TOKENS, width = 720 } = {}) {
    const cols = Math.min(2, Math.max(1, Math.floor((width + 24) / 320)));
    const panelW = Math.floor((width - (cols - 1) * 24) / cols);
    const filas = data.serie.map((d) => ({ ...d, x: fechaPeriodo(d.period) }));
    const tiempo = [new Date(Math.min(...filas.map((d) => d.x))), new Date(Math.max(...filas.map((d) => d.x)))];
    const paneles = data.paneles.map((p) => {
      const rows = filas.filter((d) => d.serie === p.id);
      const salto = rows[0].period.includes("Q") ? 100 : 370; // días entre dos datos seguidos
      let tramo = 0;
      rows.forEach((d, i) => { if (i && (d.x - rows[i - 1].x) / 864e5 > salto) tramo += 1; d.tramo = tramo; });
      const max = rows.find((d) => d.period === p.maximo_periodo);
      const ultimo = rows.at(-1);
      const baja = rows.length > 1 && rows.at(-2).value > ultimo.value; // la etiqueta va del lado libre de la línea
      const f1 = new Intl.NumberFormat("es-MX", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
      const fig = Plot.plot({
        document: doc, width: panelW, height: 170, marginLeft: 30, marginRight: 14, marginTop: 20, marginBottom: 22,
        style: { ...baseStyle(t), fontSize: "11px" },
        x: { label: null, type: "utc", domain: tiempo, ticks: 4, tickSize: 0 },
        y: { label: null, domain: [0, p.maximo * 1.12], ticks: 4, tickSize: 0 },
        marks: [
          Plot.gridY({ stroke: t.grid, strokeOpacity: 1, ticks: 4 }),
          Plot.ruleY([0], { stroke: t.axis }),
          Plot.lineY(rows, { x: "x", y: "value", z: "tramo", stroke: t.focus, strokeWidth: 2 }),
          Plot.dot([max], { x: "x", y: "value", r: 4, fill: t.surface, stroke: t.focus, strokeWidth: 2 }),
          Plot.text([max], { x: "x", y: "value", dy: -12, fill: t.ink, text: (d) => f1.format(d.value) }),
          Plot.dot([ultimo], { x: "x", y: "value", r: 3.5, fill: t.focus, stroke: t.surface, strokeWidth: 1.5 }),
          Plot.text([ultimo], { x: "x", y: "value", dy: baja ? 14 : -12, textAnchor: "end", dx: 8, fill: t.ink,
            text: (d) => f1.format(d.value) }),
          Plot.tip(rows, Plot.pointerX({ x: "x", y: "value", fill: t.surface, stroke: t.axis,
            title: (d) => `${textoPeriodo(d.period)}\n${f1.format(d.value)}` })),
        ],
      });
      fig.setAttribute("role", "img");
      fig.setAttribute("aria-label", `${p.titulo}: máximo ${fmt1.format(p.maximo)} en ${textoPeriodo(p.maximo_periodo)}; ` +
        `${fmt1.format(p.ultimo)} en ${textoPeriodo(p.ultimo_periodo)}.`);
      fig.style.marginTop = "auto";
      return el("div", { style: "display:flex;flex-direction:column" }, [
        el("p", { class: "obs-sub", style: "margin:0;font-size:.78rem", text: p.tipo }),
        el("p", { class: "obs-panel-title", text: p.titulo }),
        el("p", { class: "obs-sub", style: "margin:0;font-size:.78rem", text: p.unidad }),
        fig,
      ]);
    });
    const hueco = el("i", { style: `display:inline-block;width:10px;height:10px;border-radius:50%;` +
      `border:2px solid ${t.focus};background:transparent` });
    return el("div", {}, [
      el("div", { class: "obs-legend" }, [el("span", {}, [hueco, "Máximo de cada serie"])]),
      el("div", { style: `display:grid;grid-template-columns:repeat(${cols},minmax(0,1fr));gap:1.2rem 24px` }, paneles),
    ]);
  }

  const veces = (n, total, unidad) => (n === total ? `en los ${fmtNum.format(total)} ${unidad} con datos`
    : `en ${fmtNum.format(n)} de los ${fmtNum.format(total)} ${unidad} con datos`);

  // Gráfica 1.3 · Crecimiento del PIB por persona de México por periodo, repartido en tres partes que suman el total.
  // Barras desde cero en la misma escala; línea delgada = rango al mover un año el inicio o el final.
  const PARTES_CRECIMIENTO = [["total", "PIB por persona"], ["productividad", "Productividad por ocupado"],
    ["ocupacion", "Proporción que trabaja"], ["edad", "Edad de trabajar"]];
  const puntos = (v) => (v > 0.04999 ? "+" : v < -0.04999 ? "−" : "") + Math.abs(v).toFixed(1);

  function panelesCrecimiento(data, { tokens: t = DEFAULT_TOKENS, width = 720 } = {}) {
    const angosto = width < 620, columnas = angosto ? 2 : 4, etiqueta = 74, sep = 12, der = 34, paso = 27;
    const area = (width - etiqueta - sep * (columnas - 1)) / columnas;
    const tramo = (f) => `${f.desde}–${f.hasta}`;
    const todos = data.partes.flatMap((f) => PARTES_CRECIMIENTO.flatMap(([k]) => [f[`${k}_min`], f[`${k}_max`]]));
    const dominio = [Math.min(...todos, 0) - 0.1, Math.max(...todos, 0) + 0.1], alto = data.partes.length * paso + 22;
    const panel = ([clave, titulo], i) => {
      const primero = i % columnas === 0, izq = primero ? etiqueta : 0;
      const filas = data.partes.map((f, k) => ({ ...f, v: f[clave], a: f[`${clave}_min`], b: f[`${clave}_max`], y: k * paso + paso / 2,
        otra: data.contraste.find((c) => c.hasta === f.hasta) }));
      const conOtra = filas.filter((f) => f.otra);
      const fig = Plot.plot({
        document: doc, width: area + izq, height: alto, marginLeft: izq, marginRight: der, marginTop: 0, marginBottom: 0,
        style: baseStyle(t), x: { domain: dominio, axis: null }, y: { domain: [0, alto], range: [0, alto], axis: null },
        marks: [
          Plot.link([-2, 2, 4], { x1: (v) => v, x2: (v) => v, y1: 0, y2: filas.length * paso, stroke: t.grid }),
          Plot.rect(filas, { x1: 0, x2: "v", y1: (f) => f.y - 6, y2: (f) => f.y + 6, fill: clave === "total" ? t.ink2 : t.focus }),
          Plot.link([0], { x1: 0, x2: 0, y1: 0, y2: filas.length * paso, stroke: t.axis }),
          Plot.link(filas, { x1: "a", x2: "b", y1: "y", y2: "y", stroke: t.muted, strokeWidth: 1.5 }),
          Plot.dot(conOtra, { x: (f) => f.otra[clave], y: "y", r: 4, fill: t.surface, stroke: t.compare, strokeWidth: 2 }),
          ...(primero ? [Plot.text(filas, { y: "y", text: tramo, frameAnchor: "left", dx: -etiqueta, textAnchor: "start", fill: t.ink2 })] : []),
          Plot.text(filas, { y: "y", text: (f) => puntos(f.v), frameAnchor: "right", dx: der - 2, textAnchor: "end", fill: t.ink,
            fontVariant: "tabular-nums" }),
          Plot.text([-2, 0, 2, 4], { x: (v) => v, y: () => alto - 9, text: (v) => `${v < 0 ? "−" : ""}${Math.abs(v)}`, fill: t.muted }),
          Plot.tip(filas, Plot.pointer({ x: "v", y: "y", fill: t.surface, stroke: t.axis, maxRadius: 90, lineWidth: 22,
            title: (f) => `${titulo}, ${tramo(f)}\nPenn World Table: ${puntos(f.v)} puntos al año\nSi se mueve un año: de ${puntos(f.a)} a ${puntos(f.b)}` +
              (f.otra ? `\nOIT y Banco Mundial${f.otra.desde !== f.desde ? ` (desde ${f.otra.desde})` : ""}: ${puntos(f.otra[clave])}` : "") })),
        ],
      });
      fig.setAttribute("role", "img");
      fig.setAttribute("aria-label", `${titulo}, puntos porcentuales al año: ` + filas.map((f) => `${tramo(f)}, ${puntos(f.v)}`).join("; ") + ".");
      return el("div", { style: `width:${area + izq}px` }, [el("p", { class: "obs-panel-title",
        style: `margin:.3rem 0 .2rem ${izq}px;line-height:1.2;min-height:2.4em;display:flex;align-items:flex-end`, text: titulo }), fig]);
    };
    const celda = (tag, texto, clase) => el(tag, { text: texto, ...(clase ? { class: clase } : {}) });
    const fila = (fuente, f) => el("tr", {}, [celda("td", tramo(f)), celda("td", fuente),
      ...PARTES_CRECIMIENTO.map(([k]) => celda("td", puntos(f[k]), "num"))]);
    return el("div", {}, [
      el("div", { class: "obs-legend", role: "list" }, [
        el("span", { role: "listitem", text: "Barra: Penn World Table" }),
        el("span", { role: "listitem" }, [el("i", { style: "display:inline-block;width:8px;height:8px;border-radius:50%;" +
          `border:2px solid ${t.compare}` }), "OIT y Banco Mundial, desde 1991"]),
        el("span", { role: "listitem" }, [el("i", { style: `display:inline-block;width:16px;height:0;border-top:2px solid ${t.muted}` }),
          "Rango al mover un año el inicio o el final"])]),
      el("div", { style: `display:flex;flex-wrap:wrap;gap:.6rem ${sep}px` }, PARTES_CRECIMIENTO.map(panel)),
      el("details", {}, [
        el("summary", { text: "Ver las dos fuentes en una tabla" }),
        el("div", { class: "obs-tabla" }, el("table", {}, [
          el("thead", {}, el("tr", {}, [celda("th", "Periodo"), celda("th", "Fuente"), ...PARTES_CRECIMIENTO.map(([, n]) => celda("th", n, "num"))])),
          el("tbody", {}, [...data.partes.map((f) => fila("Penn World Table", f)),
            ...[...data.contraste, ...data.reciente].map((f) => fila("OIT y Banco Mundial", f))]),
        ])),
      ]),
    ]);
  }

  function fraseCrecimiento(data) {
    const [antes, despues] = data.largos, v = (x) => Math.abs(x).toFixed(1);
    const aporte = (f) => listar([["productividad", "la productividad"], ["ocupacion", "la proporción de personas que trabaja"],
      ["edad", "la mayor proporción de población en edad de trabajar"]].map(([k, n]) =>
      Math.abs(f[k]) < 0.05 ? `${n} casi no cambió` : `${n} ${f[k] > 0 ? "sumó" : "restó"} ${v(f[k])}`));
    const total = (f) => `${f.total > 0 ? "creció" : "cayó"} ${v(f.total)} % al año`;
    return el("p", {}, [
      el("strong", { text: `Entre ${antes.desde} y ${antes.hasta} el PIB por persona ${total(antes)}; entre ${despues.desde} y ${despues.hasta}, ${v(despues.total)} %. ` }),
      `En la primera etapa, ${aporte(antes)}. En la segunda, ${aporte(despues)}. Las cifras son puntos porcentuales al año.`]);
  }

  // Gráfica 1.6 · Posición de México en ALC: 2000 y último dato. Arriba = valor más alto que más países, no mejor.
  // El color separa los cambios que se sostienen con otros años y entre países grandes; no dice si convienen.
  const valorPos = (f, v) => `${v.toLocaleString("en-US", { minimumFractionDigits: f.decimales, maximumFractionDigits: f.decimales })}` +
    (f.unidad === "%" ? " %" : ` ${f.unidad}`);

  function posicionRegional(data, { tokens: t = DEFAULT_TOKENS, width = 720 } = {}) {
    const angosto = width < 620, izq = angosto ? 14 : 200, der = 84, paso = angosto ? 44 : 30;
    const pct = (v) => `${Math.round(v)}`;
    const panel = (filas, color, conEje) => {
      const alto = filas.length * paso + (conEje ? 24 : 4), y = (d) => filas.indexOf(d) * paso + (angosto ? 29 : paso / 2);
      const fig = Plot.plot({
        document: doc, width, height: alto, marginLeft: izq, marginRight: der, marginTop: 0, marginBottom: 0,
        style: baseStyle(t), x: { domain: [0, 100], axis: null }, y: { domain: [0, alto], range: [0, alto], axis: null },
        marks: [
          Plot.link([0, 25, 50, 75, 100], { x1: (v) => v, x2: (v) => v, y1: 0, y2: filas.length * paso, stroke: t.grid }),
          Plot.link(filas, { x1: "posicion_inicio", x2: "posicion_fin", y1: y, y2: y, stroke: color, strokeWidth: 2.5 }),
          Plot.dot(filas, { x: "posicion_inicio", y, r: 4, fill: t.surface, stroke: color, strokeWidth: 2 }),
          Plot.dot(filas, { x: "posicion_fin", y, r: 5.5, fill: color, stroke: t.surface, strokeWidth: 1.5 }),
          Plot.text(filas, angosto
            ? { text: "nombre", y: (d) => y(d) - 17, frameAnchor: "left", dx: -14, textAnchor: "start", fill: t.ink2, stroke: t.surface, strokeWidth: 4 }
            : { text: "nombre", y, frameAnchor: "left", dx: -12, textAnchor: "end", fill: t.ink2 }),
          Plot.text(filas, { text: (f) => `${pct(f.posicion_inicio)} → ${pct(f.posicion_fin)} %`, y, frameAnchor: "right", dx: der - 4,
            textAnchor: "end", fill: t.ink, fontVariant: "tabular-nums" }),
          ...(conEje ? [Plot.text([0, 50, 100], { x: (v) => v, y: () => filas.length * paso + 13, text: (v) => `${v} %`, fill: t.muted })] : []),
          Plot.tip(filas, Plot.pointer({ x: "posicion_fin", y, fill: t.surface, stroke: t.axis, maxRadius: 120, lineWidth: angosto ? 20 : 34,
            title: (f) => `${f.nombre}\n${f.periodo_inicio}: ${valorPos(f, f.valor_inicio)}, más que ${f.menores_inicio} de ${f.otros} países\n` +
              `${f.periodo_fin}: ${valorPos(f, f.valor_fin)}, más que ${f.menores_fin} de ${f.otros} países` })),
        ],
      });
      fig.setAttribute("role", "img");
      fig.setAttribute("aria-label", "Porcentaje de países de América Latina y el Caribe con un valor menor que México: " +
        filas.map((f) => `${f.nombre}, de ${pct(f.posicion_inicio)} a ${pct(f.posicion_fin)}`).join("; ") + ".");
      return fig;
    };
    const si = data.posiciones.filter((f) => f.firme), no = data.posiciones.filter((f) => !f.firme);
    const celda = (tag, texto, clase) => el(tag, { text: texto, ...(clase ? { class: clase } : {}) });
    const orden = (a, b) => (a.posicion_fin - a.posicion_inicio) - (b.posicion_fin - b.posicion_inicio);
    si.sort(orden); no.sort(orden);
    const punto = (relleno, texto) => el("span", { role: "listitem" }, [el("i", { style: "display:inline-block;width:9px;height:9px;" +
      `border-radius:50%;border:2px solid ${t.ink2};background:${relleno ? t.ink2 : "transparent"}` }), texto]);
    return el("div", {}, [
      el("div", { class: "obs-legend", role: "list" }, [punto(false, "2000"), punto(true, "Último dato")]),
      el("p", { class: "obs-panel-title", text: `Cambio firme (${si.length})` }), si.length ? panel(si, t.focus, false) : null,
      el("p", { class: "obs-panel-title", style: "margin-top:.6rem", text: `Sin un cambio firme (${no.length})` }),
      no.length ? panel(no, t.muted, true) : null,
      el("details", {}, [
        el("summary", { text: "Ver los valores y la posición en una tabla" }),
        el("div", { class: "obs-tabla" }, el("table", {}, [
          el("thead", {}, el("tr", {}, [celda("th", "Indicador"), celda("th", "México, alrededor de 2000", "num"),
            celda("th", "México, último dato", "num"), celda("th", "Mediana, 2000", "num"), celda("th", "Mediana, último", "num"),
            celda("th", "Más que… en 2000", "num"), celda("th", "Más que… hoy", "num"), celda("th", "¿Firme?")])),
          el("tbody", {}, data.posiciones.map((f) => el("tr", {}, [celda("td", f.nombre),
            celda("td", `${valorPos(f, f.valor_inicio)} (${f.periodo_inicio})`, "num"),
            celda("td", `${valorPos(f, f.valor_fin)} (${f.periodo_fin})`, "num"),
            celda("td", valorPos(f, f.mediana_inicio), "num"), celda("td", valorPos(f, f.mediana_fin), "num"),
            celda("td", `${f.menores_inicio} de ${f.otros} países`, "num"), celda("td", `${f.menores_fin} de ${f.otros} países`, "num"),
            celda("td", f.firme ? "Sí" : "No")]))),
        ])),
      ]),
    ]);
  }

  const enFrase = (nombre) => nombre.replace(/^\p{Lu}(?=\p{Ll})/u, (c) => c.toLowerCase());

  function frasePosicion(data) {
    const f = data.posiciones, si = f.filter((d) => d.firme);
    const mueve = (d) => `${enFrase(d.nombre)} (de ${Math.round(d.posicion_inicio)} a ${Math.round(d.posicion_fin)} %)`;
    const baja = si.filter((d) => d.posicion_fin < d.posicion_inicio), sube = si.filter((d) => d.posicion_fin > d.posicion_inicio);
    if (!si.length) return el("p", {}, [el("strong", { text: `En ninguno de los ${f.length} indicadores cambió la posición de México de forma firme.` })]);
    const partes = [baja.length ? `bajó en ${listar(baja.map(mueve))}` : "", sube.length ? `subió en ${listar(sube.map(mueve))}` : ""].filter(Boolean);
    const avanzan = baja.filter((d) => d.valor_fin > d.valor_inicio);
    return el("p", {}, [
      el("strong", { text: `La posición de México cambió de forma firme en ${si.length} de ${f.length} indicadores: ` }),
      `${partes.join("; ")}.` + (avanzan.length ? ` Bajar de posición no siempre es retroceder: en ${listar(avanzan.map((d) => enFrase(d.nombre)))}, ` +
        "el valor de México aumentó, pero el de otros países aumentó más." : "")]);
  }

  // Gráfica 2.2 · Cambios en 12 meses, del más al menos inusual para su propia historia. Cada fila se mide en
  // desviaciones habituales de ese indicador: así se comparan unidades distintas. El color marca lo que destaca
  // después de corregir por mirar muchos indicadores, no si conviene.
  const cambioTxt = (f, v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(f.decimales)} ${f.unidad}`;
  const unaDeCada = (p) => fmtNum.format(Math.round(1 / p));

  function listaCambios(data, { tokens: t = DEFAULT_TOKENS, width = 720 } = {}) {
    const angosto = width < 620, izq = angosto ? 2 : 250, der = angosto ? 74 : 96, paso = angosto ? 42 : 28;
    const filas = data.filas.map((f) => {
      const pos = (v) => (v - f.habitual) / f.desviacion;
      return { ...f, x: pos(f.cambio), x1: pos(f.bajo), x2: pos(f.alto) };
    });
    const tope = Math.max(...filas.flatMap((f) => [Math.abs(f.x), Math.abs(f.x1), Math.abs(f.x2)])) * 1.06;
    const grafica = (rows, conEje) => {
      const alto = rows.length * paso + (conEje ? 26 : 6);
      const y = (d) => rows.indexOf(d) * paso + (angosto ? 28 : paso / 2);
      const fig = Plot.plot({
        document: doc, width, height: alto, marginLeft: izq, marginRight: der, marginTop: 0, marginBottom: 0,
        style: baseStyle(t),
        x: { domain: [-tope, tope], axis: null }, y: { axis: null, domain: [0, alto], range: [0, alto] },
        marks: [
          Plot.link([0], { x1: 0, x2: 0, y1: 0, y2: rows.length * paso, stroke: t.axis }),
          Plot.link(rows, { x1: "x1", x2: "x2", y1: y, y2: y, stroke: t.band, strokeWidth: 10, strokeLinecap: "round" }),
          Plot.dot(rows, { x: "x", y, r: 5, fill: (d) => (d.destaca ? t.focus : t.ink2), stroke: t.surface, strokeWidth: 1.5 }),
          Plot.text(rows, angosto
            ? { text: "etiqueta", y: (d) => y(d) - 17, frameAnchor: "left", textAnchor: "start", fill: t.ink2, stroke: t.surface, strokeWidth: 4 }
            : { text: "etiqueta", y, frameAnchor: "left", dx: -10, textAnchor: "end", fill: t.ink2 }),
          Plot.text(rows, { text: (d) => cambioTxt(d, d.cambio), y, frameAnchor: "right", dx: der - 4, textAnchor: "end",
            fill: t.ink, fontVariant: "tabular-nums", fontWeight: (d) => (d.destaca ? 600 : 400) }),
          ...(conEje ? [[angosto ? "← menor" : "← menor de lo habitual", -1, "start"],
            [angosto ? "mayor →" : "mayor de lo habitual →", 1, "end"]].map(([texto, lado, ancla]) =>
            Plot.text([texto], { text: (d) => d, x: () => lado * tope, y: () => rows.length * paso + 14, fill: t.muted, textAnchor: ancla })) : []),
          Plot.tip(rows, Plot.pointer({ x: "x", y, fill: t.surface, stroke: t.axis, maxRadius: 80, lineWidth: angosto ? 20 : 34,
            title: (d) => `${d.etiqueta}\n12 meses a ${d.periodo_texto}: ${cambioTxt(d, d.cambio)}\nHabitual: ${cambioTxt(d, d.habitual)}\n` +
              `9 de cada 10 veces: de ${cambioTxt(d, d.bajo)} a ${cambioTxt(d, d.alto)}\nPor azar: 1 de cada ${unaDeCada(d.p)} veces` })),
        ],
      });
      fig.setAttribute("role", "img");
      fig.setAttribute("aria-label", `Cambios en 12 meses, del más al menos inusual: ` +
        rows.map((d) => `${d.etiqueta}, ${cambioTxt(d, d.cambio)}`).join("; ") + ".");
      return fig;
    };
    const si = filas.filter((f) => f.destaca), no = filas.filter((f) => !f.destaca);
    const celda = (tag, texto, clase) => el(tag, { text: texto, ...(clase ? { class: clase } : {}) });
    const punto = (color, texto) => el("span", { role: "listitem" }, [el("i", { style: "display:inline-block;width:10px;" +
      `height:10px;border-radius:50%;background:${color}` }), texto]);
    const episodios = new Map();
    for (const e of data.retro.episodios) episodios.set(e.etiqueta, [...(episodios.get(e.etiqueta) ?? []), e.texto]);
    return el("div", {}, [
      el("div", { class: "obs-legend", role: "list" }, [punto(t.focus, "Destaca"), punto(t.ink2, "No destaca"),
        el("span", { role: "listitem" }, [el("i", { class: "obs-key-band", style: `background:${t.band}` }),
          "Donde estuvo 9 de cada 10 veces"]), el("span", { role: "listitem", text: "Línea: lo habitual" }),
        el("span", { role: "listitem", text: "Derecha: cambio en 12 meses" })]),
      el("p", { class: "obs-panel-title", text: `Destacan (${si.length})` }),
      si.length ? grafica(si, false) : el("p", { class: "obs-sub", style: "margin:.1rem 0 .8rem", text: "Ninguno en sus últimos datos." }),
      no.length ? el("p", { class: "obs-panel-title", text: `No destacan (${no.length}), del más al menos inusual` }) : null,
      no.length ? grafica(no, true) : null,
      el("details", {}, [
        el("summary", { text: "Ver los cambios en una tabla" }),
        el("div", { class: "obs-tabla" }, el("table", {}, [
          el("thead", {}, el("tr", {}, [celda("th", "Indicador"), celda("th", "12 meses a"), celda("th", "Cambio", "num"),
            celda("th", "Habitual", "num"), celda("th", "9 de cada 10 veces", "num"), celda("th", "Por azar, 1 de cada", "num")])),
          el("tbody", {}, filas.map((f) => el("tr", {}, [celda("td", f.etiqueta), celda("td", f.periodo_texto),
            celda("td", cambioTxt(f, f.cambio), "num"), celda("td", cambioTxt(f, f.habitual), "num"),
            celda("td", `${cambioTxt(f, f.bajo)} a ${cambioTxt(f, f.alto)}`, "num"), celda("td", unaDeCada(f.p), "num")]))),
        ])),
      ]),
      el("details", {}, [
        el("summary", { text: `Ver qué habría señalado la misma regla desde ${data.retro.desde.slice(0, 4)}` }),
        el("p", { class: "obs-sub", text: `Aplicada mes a mes de ${data.retro.desde_texto} a ${data.retro.hasta_texto}, con los datos hasta cada mes, señala algo en ${data.retro.con_alguno} de ` +
          `${data.retro.meses} meses. Usa las cifras de hoy, ya revisadas, no las que se conocían entonces.` }),
        el("div", { class: "obs-tabla" }, el("table", {}, [
          el("thead", {}, el("tr", {}, [celda("th", "Indicador"), celda("th", "Meses señalados")])),
          el("tbody", {}, [...episodios].map(([k, v]) => el("tr", {}, [celda("td", k), celda("td", v.join("; "))]))),
        ])),
      ]),
    ]);
  }

  function fraseCambios(data) {
    const n = data.filas.length, si = data.filas.filter((f) => f.destaca), a = data.filas[0];
    const nombre = (f) => f.etiqueta.replace(/ \(.*\)$/, "").replace(/^\p{Lu}(?=\p{Ll})/u, (c) => c.toLowerCase());
    const detalle = (f) => `${nombre(f)} (${cambioTxt(f, f.cambio)}; lo habitual es ${cambioTxt(f, f.habitual)})`;
    if (si.length) {
      return el("p", {}, [el("strong", { text: `${si.length === 1 ? "Destaca" : "Destacan"} ${si.length} de ${n} indicadores: ` }),
        `${listar(si.map(detalle))}.`]);
    }
    return el("p", {}, [el("strong", { text: `Ninguno de los ${n} indicadores destaca en sus últimos datos. ` }),
      `El cambio menos común es el de ${detalle(a)}. Por azar, uno así de alejado saldría 1 de cada ${unaDeCada(a.p)} veces; ` +
      `al mirar ${n} indicadores a la vez, no es raro encontrar alguno.`]);
  }

  // D2 · Participación electoral: una barra por elección; el color separa las presidenciales de las intermedias.
  function barrasEleccion(data, { tokens: t = DEFAULT_TOKENS, width = 720 } = {}) {
    const color = (d) => (d.tipo === "presidencial" ? t.focus : t.compare);
    const fig = Plot.plot({
      document: doc, width, height: 270, marginLeft: 34, marginRight: 8, marginTop: 22, marginBottom: 26,
      style: baseStyle(t),
      x: { type: "band", label: null, padding: 0.25, tickSize: 0,
        tickFormat: (d) => (width < 460 ? `’${d.slice(2)}` : d) },
      y: { label: null, domain: [0, 80], ticks: [0, 20, 40, 60, 80], tickSize: 0 },
      marks: [
        Plot.gridY([20, 40, 60, 80], { stroke: t.grid, strokeOpacity: 1 }),
        Plot.barY(data.filas, { x: "anio", y: "valor", fill: color, ry2: 4 }),
        Plot.ruleY([0], { stroke: t.axis }),
        Plot.text(data.filas, { x: "anio", y: "valor", dy: -9, fill: t.ink,
          text: (d) => (width < 460 ? fmtNum.format(d.valor) : d.valor.toFixed(1)) }),
        Plot.tip(data.filas, Plot.pointerX({ x: "anio", y: "valor", fill: t.surface, stroke: t.axis,
          title: (d) => `${d.anio} · elección ${d.tipo}\n${fmt1.format(d.valor)} % de la lista nominal\n` +
            `${fmtNum.format(d.votos)} votos de ${fmtNum.format(d.lista)} personas inscritas` })),
      ],
    });
    fig.setAttribute("role", "img");
    fig.setAttribute("aria-label", data.filas.map((d) => `${d.anio}: ${fmt1.format(d.valor)} %`).join("; "));
    return el("div", {}, [legend([{ label: "Elección presidencial", color: t.focus, kind: "band" },
      { label: "Elección intermedia (diputaciones)", color: t.compare, kind: "band" }]),
      el("p", { class: "obs-sub", style: "margin:0;font-size:.78rem", text: "% de la lista nominal que votó" }), fig]);
  }

  function fraseParticipacion(data) {
    const p = data.promedios.presidencial, i = data.promedios.intermedia, u = data.filas.at(-1), j = data.judicial;
    return el("p", {}, [`En ${u.anio} votó el ${fmt1.format(u.valor)} % de la lista nominal. Desde ${data.filas[0].anio}, ` +
      `las elecciones presidenciales promedian ${fmt1.format(p.valor)} % y las intermedias, ${fmt1.format(i.valor)} %. En la ` +
      `elección judicial de ${j.anio}, que fue la primera de su tipo, votó el ${fmt1.format(j.valor)} % (`,
      el("a", { href: j.url, text: "INE" }), ")."]);
  }

  // D2 · Una autoridad por panel, con la misma escala: % que la considera efectiva y % que la considera corrupta.
  function panelesAutoridades(data, { tokens: t = DEFAULT_TOKENS, width = 720 } = {}) {
    const cols = Math.max(2, Math.min(3, Math.floor((width + 20) / 230)));
    const w = Math.floor((width - (cols - 1) * 20) / cols);
    const medidas = [{ id: "efectividad", texto: "La consideran efectiva", color: t.focus },
      { id: "corrupcion", texto: "La consideran corrupta", color: t.compare }];
    const paneles = data.paneles.map((p) => {
      const rows = data.serie.filter((d) => d.panel === p.id).map((d) => ({ ...d, x: +d.period }));
      const fin = medidas.map((m) => ({ ...m, x: +p[m.id].periodo, y: p[m.id].fin }));
      // Si las dos líneas terminan casi juntas, las etiquetas se separan (el punto queda en su valor).
      const [baja, alta] = [...fin].sort((a, b) => a.y - b.y), falta = Math.max(0, 12 - (alta.y - baja.y)) / 2;
      alta.yTexto = alta.y + falta;
      baja.yTexto = baja.y - falta;
      const porAnio = d3group(rows, (d) => d.period);
      const fig = Plot.plot({
        document: doc, width: w, height: 140, marginLeft: 32, marginRight: 24, marginTop: 8, marginBottom: 20,
        style: { ...baseStyle(t), fontSize: "11px" },
        x: { label: null, domain: [2011, Math.max(...data.serie.map((d) => +d.period))], ticks: [2011, 2018, 2025],
          tickFormat: "d", tickSize: 0 },
        y: { label: null, domain: [0, 100], ticks: [0, 50, 100], tickSize: 0 },
        marks: [
          Plot.gridY([0, 50, 100], { stroke: t.grid, strokeOpacity: 1 }),
          ...medidas.map((m) => Plot.lineY(rows.filter((d) => d.serie === m.id), { x: "x", y: "value", stroke: m.color,
            strokeWidth: 2 })),
          Plot.dot(fin, { x: "x", y: "y", r: 3, fill: "color", stroke: t.surface, strokeWidth: 1 }),
          Plot.text(fin, { x: "x", y: "yTexto", dx: 6, textAnchor: "start", fill: t.ink,
            text: (d) => fmtNum.format(d.y) }),
          Plot.tip(rows.filter((d) => d.serie === "efectividad"), Plot.pointerX({ x: "x", y: "value", fill: t.surface,
            stroke: t.axis, lineWidth: 12, title: (d) => `${d.period}\n` + medidas.flatMap((m) => {
              const f = porAnio.get(d.period).find((r) => r.serie === m.id);
              return f ? [`${m.id === "efectividad" ? "Efectiva" : "Corrupta"}: ${fmt1.format(f.value)} %`] : [];
            }).join("\n") })),
        ],
      });
      fig.setAttribute("role", "img");
      fig.setAttribute("aria-label", `${p.titulo}: ${medidas.map((m) => `${m.texto.toLowerCase()} ${fmt1.format(p[m.id].fin)} % ` +
        `en ${p[m.id].periodo} (${fmt1.format(p[m.id].inicio)} % en ${p[m.id].desde})`).join("; ")}.`);
      fig.style.marginTop = "auto";
      return el("div", { style: "display:flex;flex-direction:column" }, [
        el("p", { class: "obs-panel-title", text: p.titulo }), fig]);
    });
    const celda = (tag, texto, clase) => el(tag, { text: texto, ...(clase ? { class: clase } : {}) });
    const par = (m) => [`${fmt1.format(m.inicio)} (${m.desde})`, fmt1.format(m.fin)];
    const ultimo = data.paneles[0].efectividad.periodo;
    return el("div", {}, [
      legend(medidas.map((m) => ({ label: m.texto, color: m.color }))),
      el("p", { class: "obs-sub", style: "margin:0 0 .5rem;font-size:.78rem", text: "% de quienes identifican a esa autoridad" }),
      el("div", { style: `display:grid;grid-template-columns:repeat(${cols},minmax(0,1fr));gap:1rem 20px` }, paneles),
      el("details", {}, [
        el("summary", { text: "Ver el primer y el último dato de cada autoridad en una tabla" }),
        el("div", { class: "obs-tabla" }, el("table", {}, [
          el("thead", {}, el("tr", {}, [celda("th", "Autoridad"), celda("th", "Efectiva, primer dato", "num"),
            celda("th", `Efectiva, ${ultimo}`, "num"), celda("th", "Corrupta, primer dato", "num"),
            celda("th", `Corrupta, ${ultimo}`, "num")])),
          el("tbody", {}, data.paneles.map((p) => el("tr", {}, [celda("td", p.titulo),
            ...[...par(p.efectividad), ...par(p.corrupcion)].map((x) => celda("td", x, "num"))]))),
        ])),
      ]),
    ]);
  }

  // «y» pasa a «e» antes del sonido i: «exportaciones e importaciones».
  const listar = (xs) => (xs.length < 2 ? xs.join("")
    : `${xs.slice(0, -1).join(", ")} ${/^h?[ií](?!e)/i.test(xs.at(-1)) ? "e" : "y"} ${xs.at(-1)}`);

  function fraseAutoridades(data) {
    const p = data.paneles, a = p[0], z = p.at(-1), n = fmtNum.format;
    const sube = p.filter((d) => d.efectividad.cambio > data.umbral);
    const masCorruptas = p.filter((d) => d.corrupcion.cambio > data.umbral);
    const menos = p.filter((d) => d.corrupcion.cambio < -data.umbral);
    return el("p", { text: `En ${a.efectividad.periodo}, la autoridad que más gente considera efectiva es ${a.nombre} (${n(a.efectividad.fin)} de ` +
      `cada 100) y la que menos, ${z.nombre} (${n(z.efectividad.fin)} de cada 100). Desde el primer dato de cada una, la ` +
      `efectividad percibida subió más de ${n(data.umbral)} puntos en ${sube.length === p.length ? `las ${p.length}` : `${sube.length} de las ${p.length}`}. La percepción de ` +
      `corrupción bajó más de ${n(data.umbral)} puntos en ${menos.length}` + (masCorruptas.length
        ? ` y subió en ${masCorruptas.length}: ${listar(masCorruptas.map((d) => `${d.nombre} (de ${n(d.corrupcion.inicio)} a ${n(d.corrupcion.fin)})`))}.` : ".") });
  }

  // D2 · Expertos (V-Dem, con margen) y encuestas (INEGI), una fila por tema. Cada panel tiene su propia escala.
  function panelesExpertos(data, { tokens: t = DEFAULT_TOKENS, width = 720 } = {}) {
    const cols = width >= 560 ? 2 : 1;
    const w = Math.floor((width - (cols - 1) * 28) / cols);
    const filas = data.serie.map((d) => ({ ...d, x: +d.period }));
    const rango = [Math.min(...filas.map((d) => d.x)), Math.max(...filas.map((d) => d.x))];
    const panel = (tipo, titulo, unidad, tope, lineas) => {
      const f = tope === 1 ? fmt2 : fmt1;
      const rows = filas.filter((d) => lineas.some((l) => l.id === d.serie));
      const color = Object.fromEntries(lineas.map((l) => [l.id, l.color]));
      const fin = lineas.map((l) => ({ ...rows.filter((d) => d.serie === l.id).at(-1), texto: l.texto }));
      const fig = Plot.plot({
        document: doc, width: w, height: 190, marginLeft: 30, marginRight: 40, marginTop: 12, marginBottom: 22,
        style: { ...baseStyle(t), fontSize: "11px" },
        x: { label: null, domain: rango, ticks: [2011, 2015, 2020, 2025], tickFormat: "d", tickSize: 0 },
        y: { label: null, domain: [0, tope], ticks: 5, tickSize: 0 },
        marks: [
          Plot.gridY({ stroke: t.grid, strokeOpacity: 1, ticks: 5 }), Plot.ruleY([0], { stroke: t.axis }),
          Plot.areaY(rows.filter((d) => d.bajo != null), { x: "x", y1: "bajo", y2: "alto", fill: t.focus, fillOpacity: 0.2 }),
          ...lineas.map((l) => Plot.lineY(rows.filter((d) => d.serie === l.id), { x: "x", y: "value", stroke: l.color, strokeWidth: 2 })),
          // En encuestas cada dato es un punto: entre dos ediciones la línea solo los une.
          Plot.dot(rows.filter((d) => d.bajo == null), { x: "x", y: "value", r: 2.5, fill: (d) => color[d.serie] }),
          Plot.dot(fin, { x: "x", y: "value", r: 3.5, fill: (d) => color[d.serie], stroke: t.surface, strokeWidth: 1.5 }),
          Plot.text(fin, { x: "x", y: "value", dx: 7, textAnchor: "start", fill: t.ink, text: (d) => f.format(d.value) }),
          Plot.tip(rows, Plot.pointer({ x: "x", y: "value", fill: t.surface, stroke: t.axis, lineWidth: 18,
            title: (d) => `${d.period}\n` + (d.bajo == null ? `${lineas.find((l) => l.id === d.serie).texto}: ${f.format(d.value)}`
              : conMargen(d.value, d.bajo, d.alto)) })),
        ],
      });
      fig.setAttribute("role", "img");
      fig.setAttribute("aria-label", `${titulo}. ` + fin.map((d) => `${d.texto}: ${f.format(d.value)} en ${d.period}`).join("; ") + ".");
      fig.style.marginTop = "auto";
      return el("div", { style: "display:flex;flex-direction:column" }, [
        el("p", { class: "obs-sub", style: "margin:0;font-size:.78rem", text: tipo }),
        el("p", { class: "obs-panel-title", text: titulo }),
        el("p", { class: "obs-sub", style: "margin:0;font-size:.78rem", text: unidad }),
        lineas.length > 1 ? legend(lineas.map((l) => ({ label: l.texto, color: l.color }))) : null, fig]);
    };
    const una = (id, texto) => [{ id, texto, color: t.focus }];
    return el("div", {}, [
      legend([{ label: "Margen de incertidumbre (solo expertos)", color: t.band, kind: "band" }]),
      el("div", { style: `display:grid;grid-template-columns:repeat(${cols},minmax(0,1fr));gap:1.4rem 28px` }, [
        panel("Corrupción · expertos", "Corrupción política", "Índice de 0 a 1; más alto = más corrupción", 1, una("corrupcion", "Índice")),
        panel("Corrupción · encuesta", "Vivieron corrupción al hacer un trámite", "Por cada 100 habitantes, ciudades de 100 mil o más", 25,
          una("tramites", "Por cada 100")),
        panel("Tribunales · expertos", "Control judicial al Ejecutivo", "Índice de 0 a 1; más alto = más control", 1, una("tribunales", "Índice")),
        panel("Tribunales · encuesta", "Opinión sobre juezas y jueces", "% de quienes los identifican, todo el país", 100, [
          { id: "jueces_efectivos", texto: "Efectivos", color: t.focus }, { id: "jueces_corruptos", texto: "Corruptos", color: t.compare }]),
      ]),
    ]);
  }

  function fraseExpertos(data) {
    const c = data.temas.corrupcion, j = data.temas.tribunales, n = fmtNum.format;
    const v = (d) => `${fmt2.format(d.value)} en ${d.period}`;
    const mueve = (e) => (!e.supera_margen ? "no cambia de forma concluyente" : e.sube ? "sube" : "baja");
    const cambio = (e) => `${mueve(e)} (${v(e.inicio)}; ${v(e.fin)})`;
    const alterno = c.alterno && c.alterno.supera_margen !== c.expertos.supera_margen
      ? ` Ese resultado depende del año inicial: si se parte de ${c.alterno.inicio.period}, el cambio ` +
        `${c.alterno.supera_margen ? "supera el" : "cabe dentro del"} margen de incertidumbre.` : "";
    return el("ul", {}, [
      el("li", {}, [el("strong", { text: "Corrupción: " }), `el índice de expertos ${cambio(c.expertos)}, mientras que las personas que la ` +
        `vivieron en trámites pasan de ${fmt1.format(c.gente.inicio)} por cada 100 en ${c.gente.desde} a ${fmt1.format(c.gente.fin)} en ` +
        `${c.gente.periodo}.${alterno}`]),
      el("li", {}, [el("strong", { text: "Tribunales: " }), `el control judicial al Ejecutivo ${cambio(j.expertos)}, según los expertos. ` +
        `Entre la gente que identifica a las juezas y los jueces, quienes los consideran efectivos pasan de ${n(j.gente.inicio)} de cada 100 ` +
        `en ${j.gente.desde} a ${n(j.gente.fin)} en ${j.gente.periodo}, y quienes los consideran corruptos ` +
        (n(j.corruptos.inicio) === n(j.corruptos.fin) ? `siguen en ${n(j.corruptos.fin)}.`
          : `pasan de ${n(j.corruptos.inicio)} a ${n(j.corruptos.fin)}.`)]),
    ]);
  }

  function fraseEconomia(data) {
    const r = data.resumen;
    return el("p", { text: `En ${textoPeriodo(r.periodo)}, la situación del hogar recibió ${fmt1.format(r.cerca)} puntos y ` +
      `la del país, ${fmt1.format(r.lejos)}. El hogar ha salido mejor calificado que el país ` +
      `${veces(r.cerca_mayor, r.periodos, "meses")}, desde ${textoPeriodo(r.desde)}.` });
  }

  function fraseCercania(data) {
    const r = data.resumen;
    return el("p", { text: `En ${r.periodo}, ${fmtNum.format(r.cerca)} de cada 100 personas consideraron insegura su colonia y ` +
      `${fmtNum.format(r.lejos)} de cada 100, su estado. El estado se percibe más inseguro que la colonia ` +
      `${veces(r.lejos_mayor, r.periodos, "años")}, desde ${r.desde}.` });
  }

  function fraseDelitos(data) {
    const p = Object.fromEntries(data.paneles.map((d) => [d.id, d]));
    const anios = data.paneles.map((d) => +d.maximo_periodo.slice(0, 4));
    const [a, b] = [Math.min(...anios), Math.max(...anios)];
    const baja = (d) => `${fmtNum.format(Math.abs(d.cambio_pct))} %`;
    return el("p", { text: `Las cuatro medidas llegaron a su máximo ${a === b ? `en ${a}` : `entre ${a} y ${b}`}. Desde entonces, ` +
      `las víctimas de algún delito bajaron ${baja(p.victimas)}, los homicidios ${baja(p.homicidios)} y la percepción de ` +
      `inseguridad en la ciudad ${baja(p.ciudad)}. La percepción sobre el estado bajó ${baja(p.estado)}.` });
  }

  // D3 · Cambio entre dos años con los dos márgenes a la vista, separando lo que supera la incertidumbre.
  function cambioIntervalos(data, { tokens: t = DEFAULT_TOKENS, width = 720 } = {}) {
    const angosto = width < 560;
    const izq = angosto ? 112 : 150, der = 52;
    const signo = (v) => (Math.abs(v) < 0.005 ? "" : v > 0 ? "+" : "−") + fmt2.format(Math.abs(v));
    const color = (d) => (d.geo_id === data.foco ? t.focus : t.ink2);
    const grafica = (rows, conEje) => {
      const p = Plot.plot({
        document: doc, width, height: rows.length * 28 + (conEje ? 26 : 8), marginLeft: izq, marginRight: der,
        marginTop: 4, marginBottom: conEje ? 22 : 4, style: baseStyle(t),
        x: { domain: [0, 1], ticks: 5, tickSize: 0, label: null, axis: conEje ? "bottom" : null },
        y: { domain: rows.map((d) => d.nombre), label: null, axis: null },
        marks: [
          Plot.gridX([0, 0.2, 0.4, 0.6, 0.8, 1], { stroke: t.grid, strokeOpacity: 1 }),
          Plot.ruleY(rows, { y: "nombre", x1: "inicio_bajo", x2: "inicio_alto", stroke: t.muted, strokeWidth: 2,
            strokeOpacity: 0.55, dy: -4 }),
          Plot.ruleY(rows, { y: "nombre", x1: "fin_bajo", x2: "fin_alto", stroke: color, strokeWidth: 2, dy: 4 }),
          Plot.dot(rows, { x: "inicio", y: "nombre", r: 3.5, fill: t.surface, stroke: t.muted, strokeWidth: 1.5, dy: -4 }),
          Plot.dot(rows, { x: "fin", y: "nombre", r: 4, fill: color, stroke: t.surface, strokeWidth: 1, dy: 4 }),
          Plot.text(rows, { y: "nombre", text: "nombre", frameAnchor: "left", dx: -8, textAnchor: "end",
            fill: (d) => (d.geo_id === data.foco ? t.ink : t.ink2), fontWeight: 400, lineWidth: angosto ? 9 : 20 }),
          Plot.text(rows, { y: "nombre", text: (d) => signo(d.cambio), frameAnchor: "right", dx: der - 4,
            textAnchor: "end", fill: t.ink, fontVariant: "tabular-nums" }),
          Plot.tip(rows, Plot.pointer({ x: "fin", y: "nombre", fill: t.surface, stroke: t.axis,
            lineWidth: angosto ? 14 : 30, maxRadius: 60,
            title: (d) => `${d.nombre}\n${data.anio_inicio}: ${conMargen(d.inicio, d.inicio_bajo, d.inicio_alto)}\n` +
              `${data.anio_fin}: ${conMargen(d.fin, d.fin_bajo, d.fin_alto)}\nCambio: ${signo(d.cambio)}` })),
        ],
      });
      p.setAttribute("role", "img");
      p.setAttribute("aria-label", rows.map((d) => `${d.nombre}: ${signo(d.cambio)}`).join("; "));
      return p;
    };
    const si = data.filas.filter((d) => d.supera_margen), no = data.filas.filter((d) => !d.supera_margen);
    const celda = (tag, texto, clase) => el(tag, { text: texto, ...(clase ? { class: clase } : {}) });
    const punto = (relleno, texto) => el("span", {}, [el("i", { style: "display:inline-block;width:9px;height:9px;" +
      `border-radius:50%;border:2px solid ${relleno ? t.ink2 : t.muted};background:${relleno ? t.ink2 : "transparent"}` }), texto]);
    return el("div", {}, [
      el("div", { class: "obs-legend" }, [punto(false, data.anio_inicio), punto(true, data.anio_fin),
        el("span", { text: "Barra: margen de incertidumbre" }), el("span", { text: "Derecha: cambio" })]),
      el("p", { class: "obs-panel-title", text: `El cambio supera el margen de incertidumbre (${si.length} países)` }),
      grafica(si, false),
      el("p", { class: "obs-panel-title", style: "margin-top:.8rem",
        text: `El cambio cabe dentro del margen: no concluyente (${no.length} países)` }),
      grafica(no, true),
      el("details", {}, [
        el("summary", { text: "Ver la clasificación de régimen de V-Dem por país en una tabla" }),
        el("div", { class: "obs-tabla" }, el("table", {}, [
          el("thead", {}, el("tr", {}, [celda("th", "País"), celda("th", `Índice ${data.anio_fin}`, "num"),
            celda("th", data.anio_inicio), celda("th", data.anio_fin)])),
          el("tbody", {}, [...data.filas].sort((a, b) => a.nombre.localeCompare(b.nombre, "es")).map((d) =>
            el("tr", {}, [celda("td", d.nombre), celda("td", conMargen(d.fin, d.fin_bajo, d.fin_alto), "num"),
              celda("td", d.clase_inicio), celda("td", d.clase_fin)]))),
        ])),
      ]),
    ]);
  }

  // D2 · INEGI frente a la ONU: qué dice cada una y cuánto difieren.
  function tablaInegiOnu(data) {
    const val = (v, f) => (f === "conteo" ? (v >= 1e7 ? `${fmt1.format(v / 1e6)} millones`
      : v >= 1e6 ? `${fmt2.format(v / 1e6)} millones` : fmtNum.format(v)) : f === "tasa" ? fmt2.format(v) : `${fmt1.format(v)} años`);
    const dif = (f) => {
      const d = Math.abs(f.diferencia) < 10 ? 1 : 0;
      const n = new Intl.NumberFormat("es-MX", { minimumFractionDigits: d, maximumFractionDigits: d }).format(Math.abs(f.diferencia));
      return `${f.diferencia < 0 ? "−" : "+"}${n} ${f.formato === "edad" ? "años" : "%"}`;
    };
    const titulos = ["Qué se compara", "Año", "INEGI", "ONU", "INEGI frente a la ONU"];
    const nota = data.filas.find((f) => f.nota)?.nota;
    return el("div", {}, [el("div", { class: "obs-tabla obs-apilable" }, el("table", {}, [
      el("thead", {}, el("tr", {}, titulos.map((x) => el("th", {}, x)))),
      el("tbody", {}, data.filas.map((f) => el("tr", {}, [f.tema, f.periodo, val(f.inegi, f.formato) + (f.nota ? "*" : ""),
        val(f.onu, f.formato) + (f.proyeccion ? " (proyección)" : ""), dif(f)]
        .map((x, i) => el("td", { "data-titulo": titulos[i] }, x))))),
    ])),
    nota ? el("p", { class: "obs-source", text: `* ${nota}.` }) : null,
    el("p", { class: "obs-source" }, ["Hijos por mujer, INEGI: ", el("a", { href: data.cita.url, text: data.cita.fuente }),
      `. ${data.cita.referencia} Consultado el ${data.cita.consultado}.`])]);
  }

  // D2 · Los hallazgos de la comparación, calculados con los datos.
  function fraseInegiOnu(data) {
    const nac = (p) => data.filas.find((f) => f.tema === "Nacimientos ocurridos" && f.periodo === p);
    const def = data.filas.find((f) => f.tema === "Defunciones");
    const [a, b] = [nac(data.nac_primero), nac(data.nac_ultimo)];
    const pct = (f) => `${(Math.abs(f.diferencia) < 1 ? fmt1 : fmtNum).format(Math.abs(f.diferencia))} %`;
    const lado = (f) => (f.diferencia < 0 ? "menos" : "más");
    return el("p", { text: `En nacimientos, las dos fuentes diferían ${pct(a)} en ${a.periodo}. Para ${b.periodo}, INEGI ` +
      `cuenta ${pct(b)} ${lado(b)} que la ONU: ${fmt2.format(b.inegi / 1e6)} millones registrados hasta ${data.anio_registro}, ` +
      `frente a ${fmt2.format(b.onu / 1e6)} millones estimados. En defunciones, la diferencia es de ${pct(def)} en ${def.periodo}.` });
  }

  function fraseNacimientos(data) {
    const mov = (v) => (Math.abs(v) < 0.05 ? "no cambiaron" : `${v > 0 ? "subieron" : "bajaron"} ${fmt1.format(Math.abs(v))} %`);
    return el("p", { text: `En ${data.fin}, los nacimientos registrados ${mov(data.cambio_registrados)} frente a ${data.anterior}. ` +
      `Pero ${fmtNum.format(data.de_otros_anios)} de cada 100 de esos registros son de personas que nacieron en años anteriores. ` +
      `Si se cuentan solo los que nacieron y se registraron el mismo año, ${mov(data.cambio_mismo_anio)}.` });
  }

  // D3 · México según varias fuentes: cada una con su escala, su margen (si lo publica) y sus propias palabras.
  function tablaFuentes(data) {
    const val = (f, x) => (f.escala === 1 ? (x.bajo == null ? fmt2.format(x.valor) : conMargen(x.valor, x.bajo, x.alto))
      : `${fmtNum.format(x.valor)} de ${f.escala}`);
    const cambia = (f) => (f.supera_margen == null ? "No publica margen" : f.supera_margen ? "Sí" : "No: es un cambio no concluyente");
    const titulos = ["Fuente", "Qué mide", data.anio_inicio, data.anio_fin, "¿El cambio supera su margen?",
      "Cómo describe a México"];
    // En el teléfono cada fila se vuelve una tarjeta y data-titulo hace de encabezado.
    const fila = (celdas) => el("tr", {}, celdas.map((x, i) => el("td", { "data-titulo": titulos[i] }, x)));
    const citas = data.filas.filter((f) => f.referencia);
    return el("div", {}, [el("div", { class: "obs-tabla obs-apilable" }, el("table", {}, [
      el("thead", {}, el("tr", {}, titulos.map((x) => el("th", {}, x)))),
      el("tbody", {}, data.filas.map((f) => fila([el("a", { href: f.url, text: f.fuente }), f.mide,
        val(f, f.inicio), val(f, f.fin), cambia(f), f.descripcion]))),
    ])),
    el("p", { class: "obs-source", text: "Entre paréntesis, el margen de incertidumbre (68 %)." }),
    el("details", {}, [
      el("summary", { text: "De dónde salen las cifras citadas" }),
      el("ul", {}, citas.map((f) => el("li", {}, [`${f.fuente}: ${f.referencia} Consultado el ${f.consultado}. `,
        el("a", { href: f.url, text: f.url }),
        ...(f.url_inicio ? [` (${data.anio_fin}) y `, el("a", { href: f.url_inicio, text: f.url_inicio }),
          ` (${data.anio_inicio})`] : [])]))),
    ])]);
  }

  // D3 · Lo que se puede decir de la comparación, calculado con los datos (no escrito a mano).
  function fraseFuentes(data) {
    const f = data.filas, bajan = f.filter((x) => x.fin.valor < x.inicio.valor).length;
    const dir = bajan === f.length ? `Las ${f.length} fuentes registran una baja en México entre`
      : bajan === 0 ? `Ninguna de las ${f.length} fuentes registra una baja en México entre`
      : `${bajan} de ${f.length} fuentes registran una baja en México entre`;
    const con = f.filter((x) => x.supera_margen != null), si = con.filter((x) => x.supera_margen);
    const lista = (xs) => xs.map((x) => x.fuente).join(" y ");
    const margen = si.length === con.length ? `En ${lista(con)} el cambio es mayor que su margen de incertidumbre.`
      : si.length === 0 ? `En ${lista(con)} el cambio cabe dentro del margen de incertidumbre.`
      : `En ${lista(si)} el cambio es mayor que su margen de incertidumbre; en ${lista(con.filter((x) => !x.supera_margen))}, no.`;
    return el("p", { text: `${dir} ${data.anio_inicio} y ${data.anio_fin}. ${margen} Tampoco describen al país de la misma manera.` });
  }

  // D3 · Frase con el dato de México, escrita con los valores publicados.
  function fraseDemocracia(data) {
    const m = data.mexico;
    const [clase, resto] = m.clase_fin.split(" (");
    return el("p", {}, [el("span", { class: "obs-tag", text: "DATO" }), " ",
      `Según V-Dem, el índice de democracia electoral de México es ${conMargen(m.fin, m.fin_bajo, m.fin_alto)} en ` +
      `${data.anio_fin}, frente a ${conMargen(m.inicio, m.inicio_bajo, m.inicio_alto)} en ${data.anio_inicio}. ` +
      `Desde ${m.clase_desde}, esa fuente lo clasifica como «${clase.toLowerCase()}»` +
      (resto ? `, aunque aclara que ${resto.replace(/\)$/, "")}: está cerca del umbral entre ambas categorías.` : ".")]);
  }

  return { panelesCrecimiento, fraseCrecimiento, posicionRegional, frasePosicion, listaCambios, fraseCambios, barrasEleccion, fraseParticipacion, panelesAutoridades, fraseAutoridades, panelesExpertos, fraseExpertos,
    panelesPropios, fraseEconomia, fraseCercania, fraseDelitos, tablaInegiOnu, fraseInegiOnu, fraseNacimientos, panelesIntervalo, cambioIntervalos, tablaFuentes, fraseFuentes, fraseDemocracia, mapaPercentiles, legend, serieDistribucion, multiplesReferencia, abanico, lineasTramos, pesas,
    panelesDefiniciones, dosFuentes, seriePreliminar, barrasEstatus, lineasSeries, puntosOrdenados, dispersion,
    serieMensual, tarjetas, procedencia, advertencias };
}

function d3group(rows, key) {
  const m = new Map();
  for (const r of rows) {
    const k = key(r);
    if (!m.has(k)) m.set(k, []);
    m.get(k).push(r);
  }
  for (const v of m.values()) v.sort((a, b) => year(a) - year(b));
  return m;
}
