const $ = selector => document.querySelector(selector);
const familyNames = {estojo: "Estojos", pote: "Potes", envelope: "Envelopes", bandeja: "Bandejas", saco: "Sacos"};
const price = cents => (cents / 100).toLocaleString("pt-BR", {style: "currency", currency: "BRL"});
let context = {};
let busy = false;
let catalog = [];
const sessionKey = "nitida.orcamento.ativo";
let sessionId = localStorage.getItem(sessionKey) || crypto.randomUUID();
let revision = 0;
const greeting = "O que você quer embalar? Me diga o produto e as medidas de uma peça (comprimento × largura × altura). Eu procuro um modelo que caiba e mostro o preço do pacote. Se você disser quantas peças tem, calculo o pedido.";

function lockControls(locked) {
  busy = locked;
  for (const id of ["send", "example", "fit-example", "saved-quotes", "new-quote", "compare-family"]) {
    $("#" + id).disabled = locked;
  }
  for (const button of document.querySelectorAll(".quote-remove")) button.disabled = locked;
}

function showQuote(ficha) {
  revision = ficha?.revisao || 0;
  context = ficha?.contexto || {};
  $("#messages").replaceChildren();
  turn("Nítida", greeting);
  for (const m of ficha?.mensagens || []) {
    turn("Você", m.pergunta);
    turn("Nítida", m.resposta);
  }
  const items = ficha?.itens || [];
  $("#quote-items").replaceChildren();
  $("#quote-summary").hidden = !items.length;
  $("#quote-meta").textContent = items.length
    ? "Ficha " + ficha.numero + " · Salva em " + new Date(ficha.atualizado).toLocaleString("pt-BR")
    : "Informe um modelo e a quantidade no chat para gerar a ficha.";
  for (const item of items) {
    const card = element("article", "");
    card.className = "quote-item";
    card.append(element("h3", item.nome),
      element("p", item.solicitadas + " un. solicitadas · " + item.fornecidas + " un. fornecidas"),
      element("p", item.pacotes + (item.pacotes === 1 ? " pacote" : " pacotes") + " × " + price(item.preco_pacote)),
      element("strong", price(item.subtotal)));
    $("#quote-items").append(card);
    const remove = element("button", "Remover da ficha");
    remove.type = "button";
    remove.className = "quote-remove";
    remove.setAttribute("aria-label", "Remover " + item.nome + " da ficha");
    remove.onclick = () => send("Remova " + item.nome + " da ficha");
    card.append(remove);
  }
  $("#quote-total").textContent = price(ficha?.total || 0);
  $("#saved-quotes").value = items.length ? sessionId : "";
}

async function listQuotes() {
  const res = await fetch("/api/orcamentos");
  if (!res.ok) throw Error("Falha ao carregar as fichas salvas.");
  const select = $("#saved-quotes");
  select.replaceChildren(new Option("Selecione uma ficha", ""));
  for (const q of await res.json()) {
    select.add(new Option("Ficha " + q.numero + " · " + new Date(q.atualizado).toLocaleDateString("pt-BR") + " · " + price(q.total), q.sessao));
  }
  if (Array.from(select.options).some(o => o.value === sessionId)) select.value = sessionId;
}

async function openQuote(id, allowDraft = false) {
  const res = await fetch("/api/orcamentos/" + encodeURIComponent(id));
  if (!res.ok && !(allowDraft && res.status === 404)) throw Error("Não foi possível abrir a ficha.");
  const data = res.ok ? await res.json() : null;
  sessionId = id;
  localStorage.setItem(sessionKey, id);
  $("#message").value = "";
  showQuote(data);
}

$("#saved-quotes").onchange = async event => {
  if (!event.target.value || busy) return;
  lockControls(true);
  try { await openQuote(event.target.value); $("#status").textContent = ""; }
  catch (error) { $("#status").textContent = error.message; $("#saved-quotes").value = sessionId; }
  finally { lockControls(false); }
};
$("#new-quote").onclick = () => {
  if (busy) return;
  sessionId = crypto.randomUUID();
  localStorage.setItem(sessionKey, sessionId);
  showQuote(null);
  $("#message").value = "";
  $("#status").textContent = "";
  $("#message").focus();
};

function element(tag, content) {
  const node = document.createElement(tag);
  node.textContent = content;
  return node;
}
function turn(who, content) {
  const item = document.createElement("div");
  item.className = who === "Você" ? "turn me" : "turn";
  item.append(element("b", who), element("p", content));
  $("#messages").append(item);
  $("#messages").scrollTop = $("#messages").scrollHeight;
}
function selectFamily(key) {
  const items = catalog.filter(p => p.sku.startsWith(key + "-"));
  for (const button of $("#families").children) button.setAttribute("aria-pressed", button.dataset.family === key);
  $("#photo").src = "/" + key + ".jpg";
  $("#photo").alt = items[0].linha + " — " + items[0].material;
  $("#line").textContent = items[0].linha;
  $("#compare-family").onclick = () => {
    send("Compare os tamanhos de " + familyNames[key].toLowerCase());
    $(".panel").scrollIntoView({block: "nearest"});
  };
  $("#products").replaceChildren();
  for (const item of items) {
    const card = document.createElement("button");
    card.className = "product";
    const spec = element("span", Object.entries(item.medidas_internas_cm).map(([k,v]) => k + " " + v + " cm").join(" · "));
    spec.className = "spec";
    card.append(element("strong",item.nome),element("b",price(item.preco_pacote_centavos)),spec,
      element("span",item.unidades_por_pacote + " un. por pacote · " + price(item.preco_unitario_centavos) + " / un."));
    card.onclick = () => { if (!busy) { $("#message").value = "Quero cotar " + item.nome.toLowerCase(); $("#message").focus(); } };
    $("#products").append(card);
  }
}
async function send(message) {
  if (busy || !message.trim()) return;
  lockControls(true);
  $("#status").textContent = "Consultando o catálogo…";
  $("#message").value = "";
  try {
    const response = await fetch("/api/chat", {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({message, context, sessao: sessionId, revisao: revision})});
    const result = await response.json();
    if (response.status === 409) {
      await openQuote(sessionId);
      throw Error("Ficha atualizada. Confira o histórico antes de reenviar.");
    }
    if (!response.ok) throw Error(result.erro);
    showQuote(result.ficha);
    $("#status").textContent = result.notice;
    try { await listQuotes(); }
    catch { $("#status").textContent = "Ficha salva. Atualize a página para recarregar a lista."; }
  } catch (error) {
    $("#status").textContent = error.message || "Falha ao conectar. Verifique o servidor.";
    $("#message").value = message;
  } finally {
    lockControls(false);
  }
}
$("form").onsubmit = event => {event.preventDefault(); send($("#message").value.trim());};
$("#example").onclick = () => send("Quanto ficam 30 potes médios?");
$("#fit-example").onclick = () => send("Tenho 30 adaptadores de 12 × 8 × 3 cm. Qual embalagem cabe?");
async function start() {
  lockControls(true);
  const response = await fetch("/api/catalogo");
  if (!response.ok) throw new Error();
  const data = await response.json();
  catalog = data.produtos;
  setupFlowExample();
  $("#mode").textContent = data.ia ? "Modo IA" : "Modo local";
  for (const [key,name] of Object.entries(familyNames)) {
    const button = element("button", name);
    button.dataset.family = key;
    button.onclick = () => selectFamily(key);
    $("#families").append(button);
  }
  selectFamily("estojo");
  await listQuotes();
  await openQuote(sessionId, true);
  lockControls(false);
}
function setupFlowExample() {
  const product = catalog.find(item => item.sku === "pote-rosca-medio");
  const quantity = $("#flow-quantity");
  const result = $("#flow-result");
  if (!product) {
    quantity.disabled = true;
    result.textContent = "Modelo indisponível no catálogo.";
    return;
  }
  function update() {
    const units = quantity.valueAsNumber;
    if (!Number.isInteger(units) || !quantity.validity.valid) {
      result.textContent = "Informe um número inteiro de 1 a 999.999.";
      return;
    }
    const pack = product.unidades_por_pacote;
    const packs = Math.ceil(units / pack);
    result.textContent = packs + (packs === 1 ? " pacote" : " pacotes") + " de " + pack +
      " · " + (packs * pack) + " unidades fornecidas · " + price(packs * product.preco_pacote_centavos) + " + frete";
  }
  quantity.addEventListener("input", update);
  update();
}
function setupWorkflow() {
  const stages = [
    {
      title: "Mensagem", file: "web/app.js", icon: "chat",
      description: "A tela reúne o texto digitado e os dados da conversa em andamento.",
      input: "“Quero 31 potes médios.”",
      output: "Uma mensagem enviada ao servidor com a identificação da sessão.",
      resource: {
        title: "Sessão", file: "Navegador", icon: "session",
        description: "O navegador lembra qual ficha estava aberta. Ao voltar, o site usa essa identificação para recuperar a conversa salva.",
        input: "A identificação da ficha ativa neste navegador.",
        output: "A sessão que o servidor deve consultar no SQLite."
      }
    },
    {
      title: "Receber pedido", file: "POST /api/chat", icon: "server",
      description: "O servidor Python verifica a mensagem e a versão da ficha antes de continuar o atendimento.",
      input: "Texto do cliente, sessão e versão da ficha.",
      output: "Mensagem validada e contexto disponível para a interpretação."
    },
    {
      title: "Interpretar", file: "app.py", icon: "branch",
      description: "Se o cliente descreve o que vai embalar, o Python compara as medidas externas da peça com as internas dos modelos do catálogo. Se faltar a altura, o chat pergunta antes de sugerir um tamanho. O cliente também pode pedir um modelo pelo nome.",
      input: "“Quero 31 potes médios.”",
      output: "Produto: pote de rosca médio. Quantidade solicitada: 31 unidades.",
      resource: {
        title: "Modelo de IA", file: "OpenAI · opcional", icon: "model",
        description: "No modo IA, o Python pode chamar o GPT-4.1 mini, modelo padrão deste projeto. Ele interpreta linguagem livre ou responde dúvidas sobre os produtos.",
        input: "Mensagem, contexto e informações do catálogo.",
        output: "Uma consulta para o Python calcular ou uma orientação para o cliente."
      }
    },
    {
      title: "Calcular pacotes", file: "Python", icon: "calc", demo: true,
      description: "O Python encontra o menor número de pacotes fechados que atende ao pedido e multiplica pelo preço do pacote.",
      input: "Quantidade pedida, unidades por pacote e preço do modelo.",
      output: "Pacotes necessários, unidades fornecidas e subtotal. Experimente abaixo.",
      resource: {
        title: "Catálogo", file: "catalogo.json", icon: "catalog",
        description: "Ao iniciar, o servidor lê os produtos da Nítida. O orçamento usa os dados comerciais do modelo escolhido.",
        input: "O modelo identificado, por exemplo, pote de rosca médio.",
        output: "Medidas, quantidade por pacote e preços cadastrados."
      }
    },
    {
      title: "Salvar e responder", file: "SQLite → chat", icon: "reply",
      description: "O servidor grava a conversa e a ficha. Depois, o site exibe a resposta no chat e atualiza o orçamento ao lado.",
      input: "Itens calculados, mensagens e contexto da sessão.",
      output: "Resposta na tela e ficha disponível em “Abrir orçamento salvo”.",
      resource: {
        title: "Banco SQLite", file: "orcamentos.sqlite3", icon: "database",
        description: "O banco fica no computador que roda o servidor. Cada sessão guarda suas mensagens e a versão atual da ficha.",
        input: "Sessão, itens, valores em centavos e histórico de mensagens.",
        output: "Orçamento gravado para consultar depois, inclusive após reiniciar o servidor."
      }
    }
  ];
  const paths = {
    chat: "M3 4h18v13H9l-5 4v-4H3z M7 9h10 M7 12h6",
    session: "M3 4h18v16H3z M3 8h18 M8 14h8",
    server: "M3 3h18v8H3z M3 14h18v7H3z M6 7h2 M6 17h2",
    branch: "M3 12h6l7-7h5 M9 12l7 7h5 M18 2l3 3-3 3 M18 16l3 3-3 3",
    model: "M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10",
    calc: "M5 2h14v20H5z M8 6h8 M8 10h2 M14 10h2 M8 14h2 M14 14h2 M8 18h2 M14 18h2",
    catalog: "M3 4h7l2 2 2-2h7v15h-7l-2 2-2-2H3z M12 6v15",
    reply: "M3 4h18v13H9l-5 4v-4H3z M7 10l3 3 6-6",
    database: "M3 6c0-5 18-5 18 0s-18 5-18 0z M3 6v12c0 5 18 5 18 0V6 M3 12c0 5 18 5 18 0"
  };
  const dialog = $("#flow-detail");
  function makeNode(step, isResource) {
    const button = element("button", "");
    button.type = "button";
    button.className = isResource ? "workflow-node resource" : "workflow-node";
    button.setAttribute("aria-haspopup", "dialog");
    button.setAttribute("aria-controls", "flow-detail");
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", paths[step.icon]);
    svg.append(path);
    button.append(svg, element("strong", step.title), element("small", step.file));
    button.addEventListener("click", () => {
      $("#flow-detail-title").textContent = step.title;
      $("#flow-file").textContent = step.file;
      $("#flow-description").textContent = step.description;
      $("#flow-in").textContent = step.input;
      $("#flow-out").textContent = step.output;
      $("#flow-demo").hidden = !step.demo;
      dialog.showModal();
    });
    return button;
  }
  for (const stage of stages) {
    const group = element("div", "");
    group.className = "workflow-stage";
    group.append(makeNode(stage, false));
    if (stage.resource) group.append(makeNode(stage.resource, true));
    $("#workflow-graph").append(group);
  }
  $("#flow-close").onclick = () => dialog.close();
}
setupWorkflow();
start().catch(() => {$("#status").textContent = "Catálogo indisponível. Reinicie o servidor e atualize a página.";});
