"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const n1 = v => v.toLocaleString("pt-BR", { maximumFractionDigits: 1 });
const n2 = v => v.toLocaleString("pt-BR", { maximumFractionDigits: 2 });
const bytes = b => b >= 1073741824 ? n1(b / 1073741824) + " GB" : b >= 1048576 ? n1(Math.round(b / 1048576)) + " MB" : Math.round(b / 1024) + " KB";
const nucleos = p => n2(p / 100) + (p >= 195 ? " núcleos" : " núcleo");
const quando = t => new Date(t * 1000).toLocaleString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const tom = f => f >= .9 ? "alerta" : f >= .75 ? "atencao" : "";
const vazio = t => `<p class="fraco">${t}</p>`;
let D, H;
const escolha = { medida: "mem", periodo: "d7", grupo: "projeto" };

function grafico(alvo, titulo, med, max, teto, formata) {
  const n = D.horas.length, x = i => n > 1 ? i * 1000 / (n - 1) : 0, y = v => 100 - Math.min(v / teto, 1) * 100;
  const linha = serie => serie.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const el = document.createElement("div");
  el.innerHTML = `<div class="cabeca"><h2>${titulo}</h2><span class="legenda"><span><i></i>média da hora</span><span><i class="a"></i>máximo da hora</span></span></div>
    <div class="eixo"><span>${formata(teto)}</span></div>
    <div class="grafico"><svg viewBox="0 0 1000 100" preserveAspectRatio="none" role="img" aria-label="${titulo} nos últimos 7 dias">
    <line class="grade" x1="0" x2="1000" y1="0" y2="0"/><line class="grade" x1="0" x2="1000" y1="50" y2="50"/><line class="grade" x1="0" x2="1000" y1="100" y2="100"/>
    <polygon class="area" points="0,100 ${linha(max)} 1000,100"/><polyline class="curva" points="${linha(med)}"/>
    <line class="mira" y1="0" y2="100" visibility="hidden"/></svg><div class="balao" hidden></div></div>
    <div class="eixo"><span>${quando(D.horas[0])}</span><span>${quando(D.horas[n - 1])}</span></div>`;
  alvo.append(el);
  const svg = el.querySelector("svg"), mira = el.querySelector(".mira"), balao = el.querySelector(".balao");
  const some = () => { balao.hidden = true; mira.setAttribute("visibility", "hidden"); };
  svg.addEventListener("pointermove", e => {
    const r = svg.getBoundingClientRect(), i = Math.max(0, Math.min(n - 1, Math.round((e.clientX - r.left) / r.width * (n - 1))));
    mira.setAttribute("x1", x(i)); mira.setAttribute("x2", x(i)); mira.setAttribute("visibility", "visible");
    balao.hidden = false;
    balao.innerHTML = `${quando(D.horas[i])}<br>média <b>${formata(med[i])}</b><br>máximo <b>${formata(max[i])}</b>`;
    const px = i / Math.max(1, n - 1) * r.width;
    balao.style.left = Math.max(0, px > r.width / 2 ? px - balao.offsetWidth - 8 : px + 8) + "px";
  });
  svg.addEventListener("pointerleave", some);
}

function agora() {
  const s = D.servidor, mem = s.mem_usada / s.mem_total, swap = s.swap_total ? s.swap_usada / s.swap_total : 0, disco = s.disco_usado / s.disco_total;
  const bloco = (nome, valor, f, nota, cor = tom(f)) => `<div class="bloco">${nome}<strong>${valor}</strong><div class="trilho"><i class="${cor}" style="width:${(f * 100).toFixed(1)}%"></i></div><span class="fraco">${nota}</span></div>`;
  $("#blocos").innerHTML = bloco("CPU", n1(s.cpu) + "%", s.cpu / 100, `${s.cpus} núcleos · carga ${n2(s.carga)} · hospedagem tirou ${n1(s.steal)}%`)
    + bloco("Memória", n1(mem * 100) + "%", mem, `${bytes(s.mem_usada)} de ${bytes(s.mem_total)}`)
    + bloco("Swap", n1(swap * 100) + "%", swap, `${bytes(s.swap_usada)} de ${bytes(s.swap_total)} · ${s.troca_alta ? "em troca agora" : "parado"}`, s.troca_alta ? "alerta" : "")
    + bloco("Disco", n1(disco * 100) + "%", disco, `${bytes(s.disco_usado)} de ${bytes(s.disco_total)}`);
  const parados = D.recursos.filter(r => r.status.startsWith("exited")).length;
  const doentes = D.recursos.filter(r => r.status.includes("unhealthy") && !r.status.startsWith("exited")).length;
  const maior = [...D.projetos].sort((a, b) => b.d7.mem - a.d7.mem)[0];
  $("#frase").textContent = `${maior.nome} é quem mais usa memória: ${bytes(maior.d7.mem)} em média na semana`;
  const avisos = [];
  if (s.troca_alta) avisos.push(`<span class="alerta">⚠ O servidor está usando o swap agora:</span> falta memória, e isso deixa tudo lento.`);
  if (s.steal >= 10) avisos.push(`<span class="atencao">⚠ A hospedagem está ficando com ${n1(s.steal)}% da CPU.</span>`);
  if (disco >= .8) avisos.push(`<span class="atencao">⚠ Disco em ${n1(disco * 100)}%.</span>`);
  if (doentes) avisos.push(`<span class="alerta">⚠ ${doentes} recurso(s) rodando sem saúde.</span> <a href="#situacao">Ver</a>`);
  if (parados) avisos.push(`${parados} recurso(s) parado(s). <a href="#situacao">Ver</a>`);
  $("#avisos").innerHTML = avisos.map(a => `<li>${a}</li>`).join("");
  $("#graficos").innerHTML = "";
  grafico($("#graficos"), "CPU do servidor", D.host.cpu_med, D.host.cpu_max, 100, v => n1(v) + "%");
  grafico($("#graficos"), "Memória do servidor", D.host.mem_med, D.host.mem_max, s.mem_total, bytes);
  const teto = Math.max(20, Math.ceil(Math.max(...D.steal.max) / 10) * 10);
  grafico($("#graficos"), "CPU que a hospedagem tirou", D.steal.med, D.steal.max, teto, v => n1(v) + "%");
}

function linhasDoPeriodo() {
  const p = escolha.periodo, m = escolha.medida;
  if (p === "d30") {
    const dias = Object.keys(H.dias).sort().slice(-30), soma = {};
    for (const d of dias) for (const [g, v] of Object.entries(H.dias[d].projetos)) {
      const a = soma[g] ||= { valor: 0, max: 0 };
      a.valor += v[m] * H.dias[d].amostras; a.max = Math.max(a.max, m === "mem" ? v.mem_max : 0);
    }
    const total = dias.reduce((t, d) => t + H.dias[d].amostras, 0);
    return { nota: dias.length < 30 ? `Média de ${dias.length} de 30 dias: o histórico ainda está crescendo` : "Média de 30 dias",
      linhas: Object.entries(soma).map(([g, a]) => ({ id: g, ...H.nomes[g], valor: a.valor / total, max: a.max, containers: [] })) };
  }
  return { nota: { agora: "Última leitura", h24: "Média de 24 horas, enquanto rodava", d7: "Média de 7 dias, enquanto rodava" }[p],
    linhas: D.projetos.map(g => ({ id: g.id, nome: g.nome, dono: g.dono, valor: g[p][m], max: p === "agora" ? 0 : g[p][m + "_max"], disco: g.disco,
      containers: g.containers.map(c => ({ nome: c.nome, valor: c[p][m], max: p === "agora" ? 0 : c[p][m + "_max"], estado: c.estado })) })) };
}

function consumo() {
  document.querySelectorAll(".seg").forEach(s => s.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", escolha[s.dataset.f] === b.dataset.v)));
  const fmt = escolha.medida === "mem" ? bytes : nucleos;
  let { linhas, nota } = linhasDoPeriodo();
  if (escolha.grupo === "dono") {
    const donos = {};
    for (const l of linhas) {
      const d = donos[l.dono] ||= { id: l.dono, nome: l.dono, valor: 0, max: 0, disco: 0, containers: [] };
      d.valor += l.valor; d.disco += l.disco || 0; d.containers.push({ nome: l.nome, valor: l.valor, max: l.max });
    }
    linhas = Object.values(donos);
  }
  linhas.sort((a, b) => b.valor - a.valor);
  const teto = Math.max(...linhas.map(l => l.valor), 1e-9);
  const abertos = new Set([...document.querySelectorAll("#ranking details[open]")].map(d => d.dataset.k));
  $("#nota").textContent = nota;
  $("#ranking").innerHTML = linhas.map(l => `<details class="linha" data-k="${esc(l.id)}"${abertos.has(l.id) ? " open" : ""}>
    <summary class="colunado"><span class="nome">${esc(l.nome)}</span><span class="medidor"><i style="width:${(l.valor / teto * 100).toFixed(1)}%"></i></span><span class="num">${fmt(l.valor)}</span></summary>
    <div class="dentro">${l.max ? vazio("Máximo no período: " + fmt(l.max)) : ""}${l.disco ? vazio("Disco (containers e volumes): " + bytes(l.disco)) : ""}
    ${l.containers.sort((a, b) => b.valor - a.valor).map(c => `<div class="item"><span>${esc(c.nome)}${c.estado && c.estado !== "running" ? ` <span class="atencao">(${esc(c.estado)})</span>` : ""}</span><span>${fmt(c.valor)}${c.max ? ` <span class="fraco">máx. ${fmt(c.max)}</span>` : ""}</span></div>`).join("")}</div>
  </details>`).join("") || vazio("Sem dados neste período.");
}

function picos() {
  for (const [m, formata, deQuem] of [["cpu", v => n1(v) + "%", nucleos], ["mem", bytes, bytes]]) {
    $("#picos-" + m).innerHTML = D.picos[m].map(p => `<div class="item"><span><b>${formata(p.valor)}</b><br><span class="fraco">${quando(p.t)}</span></span>
      <span>${p.quem.map(q => `${esc(q.projeto)} <span class="fraco">${esc(q.container)}</span> ${deQuem(q.valor)}`).join("<br>")}${p.resto ? `<br><span class="fraco">Fora dos containers, sem detalhe: ${bytes(p.resto)}</span>` : ""}</span></div>`).join("");
  }
}

function situacao() {
  const nomeEstado = r => r.status.startsWith("exited") ? "parado" : r.status.includes("unhealthy") ? "sem saúde" : r.status.startsWith("running") ? "rodando" : r.status || "sem estado";
  const item = (a, b) => `<div class="item"><span>${a}</span><span>${b}</span></div>`;
  const secao = (titulo, itens, aberto = true) => `<details${aberto ? " open" : ""}><summary class="cabeca"><h2>${titulo} (${itens.length})</h2></summary>${itens.join("") || vazio("Nada aqui.")}</details>`;
  const rec = f => D.recursos.filter(f).sort((a, b) => a.projeto.localeCompare(b.projeto))
    .map(r => item(`${esc(r.nome)}<br><span class="fraco">${esc(r.projeto)} · ${esc(r.tipo)}</span>`, esc(nomeEstado(r))));
  const reiniciando = D.projetos.flatMap(g => g.containers.filter(c => c.reinicios > 0).map(c => item(`${esc(c.nome)}<br><span class="fraco">${esc(g.nome)}</span>`, `${c.reinicios} reinício(s)`)));
  const fora = D.projetos.filter(g => g.id === "fora").flatMap(g => g.containers.map(c => item(esc(c.nome), `${bytes(c.agora.mem)} · ${esc(c.estado)}`)));
  const tipos = { "Images": "Imagens", "Containers": "Containers", "Local Volumes": "Volumes", "Build Cache": "Cache de build" };
  $("#estado").innerHTML = secao("Parados", rec(r => r.status.startsWith("exited")))
    + secao("Sem saúde", rec(r => r.status.includes("unhealthy") && !r.status.startsWith("exited")))
    + secao("Já reiniciaram", reiniciando)
    + secao("Projetos vazios", D.vazios.map(v => item(esc(v), "sem recursos")))
    + secao("Fora da Coolify", fora)
    + `<div class="cabeca"><h2>Disco do Docker</h2></div><table><tr><th>Tipo</th><th>Total</th><th>Sem uso, segundo o Docker</th></tr>${D.docker.map(d => `<tr><td>${esc(tipos[d.Type] || d.Type)}</td><td>${esc(d.Size)}</td><td>${esc(d.Reclaimable)}</td></tr>`).join("")}</table>`
    + vazio("Volume sem uso pode guardar dados de um serviço parado. Confira antes de apagar.")
    + secao("Rodando", rec(r => r.status.startsWith("running")), false);
}

function mostra() {
  const aba = ["consumo", "picos", "situacao"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "agora";
  document.querySelectorAll("main section").forEach(s => s.hidden = s.id !== aba);
  document.querySelectorAll("#menu a").forEach(a => a.hash === "#" + aba ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  $("#menu").classList.remove("aberto");
  $("#abre-menu").setAttribute("aria-expanded", "false");
}

async function carrega() {
  try {
    const le = async u => { const r = await fetch(u); if (r.status === 401) { location.href = "/login"; } if (!r.ok) throw new Error(r.status); return r.json(); };
    [D, H] = await Promise.all([le("data/vps.json"), le("data/historico.json")]);
  } catch {
    $("#atualizado").innerHTML = `<span class="alerta">Não consegui ler os dados.</span>`;
    return;
  }
  const min = Math.round((Date.now() / 1000 - D.gerado) / 60);
  $("#atualizado").innerHTML = (min > 30 ? `<span class="alerta">⚠ Coleta parada: </span>` : "") + `Atualizado em ${quando(D.gerado)}`;
  agora(); consumo(); picos(); situacao();
}

$("#abre-menu").addEventListener("click", e => e.currentTarget.setAttribute("aria-expanded", $("#menu").classList.toggle("aberto")));
document.querySelectorAll(".seg button").forEach(b => b.addEventListener("click", () => { escolha[b.parentElement.dataset.f] = b.dataset.v; consumo(); }));
addEventListener("hashchange", mostra);
mostra();
carrega();
setInterval(carrega, 300000);
