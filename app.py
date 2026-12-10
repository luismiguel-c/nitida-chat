"""Nítida · atendimento local. Inicie com python app.py."""
import argparse
import json
import math
import mimetypes
import os
import re
import sqlite3
import unicodedata
import orcamentos
import encaixe
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
CATALOG = json.loads((ROOT / "catalogo.json").read_text(encoding="utf-8"))
PRODUCTS = CATALOG["produtos"]
FAMILIES = {p["sku"].split("-")[0]: p["linha"] for p in PRODUCTS}
SIZES = ("pequeno", "medio", "grande")
FAMILY_PATTERN = "|".join(map(re.escape, FAMILIES))
FAMILY_WORD = re.compile(rf"\b({FAMILY_PATTERN})s?\b")
QUANTITY = re.compile(rf"\b(\d{{1,6}})\s*(unidades?|un|pacotes?|embalagens|pecas?|(?:{FAMILY_PATTERN})s?)\b")
SIZE_WORD = re.compile(r"\b(pequen[oa]|medi[oa]|grande)s?\b")
PUBLIC = {"/" + p.name: p for p in (ROOT / "web").iterdir() if p.is_file()}
PUBLIC["/"] = PUBLIC["/index.html"]

def plain(value):
    return "".join(c for c in unicodedata.normalize("NFD", value.lower()) if not unicodedata.combining(c))

def money(cents):
    return f"R$ {cents // 100},{cents % 100:02d}"

def measures(product):
    return ", ".join(f"{name} {n} cm" for name, n in product["medidas_internas_cm"].items())

def validate_context(raw):
    if not isinstance(raw, dict):
        return {}
    result = {}
    for key, options in (("family", FAMILIES), ("size", SIZES), ("unit", ("unidades", "pacotes"))):
        if isinstance(raw.get(key), str) and raw[key] in options:
            result[key] = raw[key]
    if type(raw.get("qty")) is int and 0 < raw["qty"] <= 999999:
        result["qty"] = raw["qty"]
    pending = raw.get("medicao")
    if isinstance(pending, dict):
        dims = pending.get("dims", [])
        if (isinstance(dims, list) and len(dims) <= 3 and
                all(v is None or type(v) in (int, float) and 0 < v <= 1000000 for v in dims)):
            result["medicao"] = {"dims": dims, "shape": "round" if pending.get("shape") == "round" else "rect",
                                "restrita": pending.get("restrita") is True, "rigida": pending.get("rigida") is True}
    return result

def normalize_size(word):
    return {"pequena": "pequeno", "media": "medio"}.get(word, word)

def compare_sizes(message, ctx):
    t = plain(message)
    if not re.search(r"\b(compar\w*|diferencas?)\b", t):
        return None
    families = set(FAMILY_WORD.findall(t))
    if not families and ctx.get("family"):
        families.add(ctx["family"])
    if len(families) != 1:
        return "Qual linha você quer comparar? Por exemplo: compare as bandejas pequenas e médias.", ctx
    family = families.pop()
    sizes = {normalize_size(s) for s in SIZE_WORD.findall(t)}
    lines = []
    for p in PRODUCTS:
        if p["linha"] == FAMILIES[family] and (not sizes or p["sku"].split("-")[-1] in sizes):
            lines.append(f"{p['nome']} — {measures(p)}. Pacote com {p['unidades_por_pacote']} un. por "
                         f"{money(p['preco_pacote_centavos'])} ({money(p['preco_unitario_centavos'])} por unidade).")
    return "\n".join(lines), {"family": family}

def remove_from_quote(message, ctx, items):
    t = plain(message).strip()
    if not re.match(r"^(?:(?:por favor[, ]+|quero |pode |gostaria de ))*(?:remov[ae]\w*|retir[ae]\w*|exclu[ai]\w*|tir[ae]\w*)\b", t):
        return None
    families = set(FAMILY_WORD.findall(t))
    sizes = {normalize_size(s) for s in SIZE_WORD.findall(t)}
    if not items:
        return "A ficha ainda não tem itens para remover.", ctx
    if not families or len(families) > 1 or len(sizes) > 1 or re.search(r"\d", t):
        return "Para retirar um modelo inteiro, informe o nome dele. Por exemplo: remova o pote pequeno.", ctx
    matches = [i for i in items if i["sku"].split("-")[0] in families and
               (not sizes or i["sku"].split("-")[-1] in sizes)]
    if not matches:
        return "Esse modelo não está na ficha atual.", ctx
    if len(matches) > 1:
        return "Qual modelo deseja retirar? " + ", ".join(i["nome"] for i in matches) + ".", ctx
    removed = matches[0]
    remaining = [i for i in items if i["sku"] != removed["sku"]]
    total = sum(i["subtotal"] for i in remaining)
    return f"Removi {removed['nome']} da ficha. Total atualizado: {money(total)}. Frete à parte.", {"lista_completa": remaining}

def find_product(family, size):
    return next(p for p in PRODUCTS if p["linha"] == FAMILIES[family] and p["sku"].endswith(size))

def pack_count(product, units):
    pack = product["unidades_por_pacote"]
    return (units + pack - 1) // pack

def quote_line(product, units):
    packs = pack_count(product, units)
    return {"sku": product["sku"], "nome": product["nome"], "solicitadas": units,
            "pacotes": packs, "fornecidas": packs * product["unidades_por_pacote"],
            "preco_pacote": product["preco_pacote_centavos"],
            "subtotal": packs * product["preco_pacote_centavos"]}

def recommend(message, previous):
    t = plain(message)
    dims, shape, rest = encaixe.dimensions(t)
    pending = previous.get("medicao")
    family_match = FAMILY_WORD.search(t)
    # Um pedido comercial explícito pode iniciar outra cotação durante a medição.
    if pending and not dims and family_match and (SIZE_WORD.search(t) or QUANTITY.search(t)):
        return None
    use = encaixe.preferred(t)
    asks_fit = re.search(r"\b(embalar|acondicionar|guardar|recomend\w*|cabe|cabem|encaixa|embalagem (?:para|pra)|(?:vou|quero) colocar|meu produto|minha peca)\b", t)
    if not family_match and re.match(r"\s*(?:eu )?tenho\s+(?:um|uma|\d+)\b", t):
        asks_fit = True
    if not (dims or pending or asks_fit or (use and not family_match)):
        return None
    grouped = re.search(r"\b(\d+)\s+[a-z]+\s+(?:junt[oa]s?\s+)?(?:por|em cada|na mesma) embalagem\b", t)
    if grouped and int(grouped[1]) > 1:
        return ("Para colocar várias peças juntas, me diga as medidas do conjunto já arrumado "
                "(comprimento × largura × altura) e quantos conjuntos quer embalar."), {"medicao": {"dims": [], "shape": "rect"}}
    if not dims and not pending and not asks_fit and re.search(r"frete|prazo|personaliz", t):
        return None
    family = family_match[1] if family_match else use
    restricted = bool(family_match or (pending and pending.get("restrita")) or use == "bandeja")
    rigid_only = bool(re.search(r"\brigid[ao]s?\b|\bfragil\b", t) or (pending and pending.get("rigida")))
    if not family and (pending or t.startswith(("mede", "as medidas", "ele mede", "ela mede"))):
        family = previous.get("family")
    ctx = {"family": family} if family else {}
    if pending and previous.get("qty"):
        ctx.update(qty=previous["qty"], unit=previous.get("unit", "unidades"))
    if len(encaixe.BOX.findall(t)) > 1:
        return "Informe as medidas de um produto por vez, em centímetros ou milímetros.", ctx
    if re.search(r"polegad|centimetros quadrados|quilometro|inches|\b(?:ft|in|metros quadrados)\b", t):
        ctx["medicao"] = {"dims": [], "shape": shape, "restrita": restricted, "rigida": rigid_only}
        return "Pode informar as medidas em cm ou mm para eu comparar com o catálogo?", ctx
    if pending:
        old = (pending.get("dims", []) + [None]*3)[:3]
        if dims and len(dims) == 3 and any(v is None for v in dims):
            dims = [v if v is not None else old[i] for i, v in enumerate(dims)]
            if pending["shape"] == "round" and "diametro" not in t:
                shape = "round"
        if not dims:
            dims, shape = old, pending["shape"]
            missing = [i for i,v in enumerate(dims) if v is None]
            last = re.fullmatch(rf"\s*{encaixe.PART}\s*[.!]?\s*", t)
            if len(missing) == 1 and last:
                dims[missing[0]] = encaixe.cm(*last.groups())
                rest = ""
    if any(v is not None and (not math.isfinite(v) or v <= 0 or v > 1000000) for v in dims):
        return "Preciso de medidas positivas. Pode reenviar comprimento × largura × altura em cm?", ctx
    quantity = re.search(r"(?<![-\d.,])\b(\d{1,6})\s*(pacotes?|unidades?|un\b|embalagens|pecas?|produtos?|conjuntos?|itens)\b", rest)
    # Também aceita “50 sabonetes de 8 x 5 x 2 cm”, com uma peça por embalagem.
    if not quantity and (dims or asks_fit):
        quantity = re.search(r"\b(?:embalar|tenho|quero|preciso de|sao|para)\s+(\d{1,6})\s+([a-z]+)", rest)
        if not quantity:
            quantity = re.match(r"\s*(\d{1,6})\s+([a-z]+)", rest)
    if quantity and quantity[2] not in ("cm", "mm", "m", "ml", "l", "kg", "g", "litros", "gramas"):
        if int(quantity[1]) == 0:
            ctx.pop("qty", None)
        else:
            ctx.update(qty=int(quantity[1]), unit="pacotes" if quantity[2].startswith("pacote") else "unidades")
    if len(dims) < 3 or None in dims:
        dims = (dims + [None]*3)[:3]
        ctx["medicao"] = {"dims": dims, "shape": shape, "restrita": restricted, "rigida": rigid_only}
        if dims.count(None) == 1:
            label = ["comprimento", "largura", "altura ou espessura"][dims.index(None)]
            return f"Falta uma medida para conferir o encaixe: {label}. Quanto mede, em cm ou mm?", ctx
        return "Quais são as medidas externas de uma peça? Escreva comprimento × largura × altura, por exemplo 12 × 8 × 3 cm. Para uma peça cilíndrica, informe diâmetro e altura.", ctx
    # Sem preferência de uso, prioriza modelos fechados e testa as outras linhas se necessário.
    rigid = ["pote", "estojo"] if shape == "round" else ["estojo", "pote"]
    if restricted and family:
        order = [family]
    else:
        order = list(dict.fromkeys(([family] if family else []) + rigid + ["envelope", "saco", "bandeja"]))
    if rigid_only:
        order = [option for option in order if option in ("estojo", "pote", "bandeja")]
    for candidate_family in order:
        candidates = [p for p in PRODUCTS if p["linha"] == FAMILIES[candidate_family] and encaixe.fits(p, dims, shape)]
        if candidates:
            family = candidate_family
            break
    else:
        where = f"da linha {FAMILIES[family]}" if len(order) == 1 else "entre as opções avaliadas"
        return (f"Nenhum modelo {where} acomoda essas medidas na posição informada. "
                "Podemos avaliar uma embalagem sob medida."), {}
    product = min(candidates, key=lambda p: math.prod(p["medidas_internas_cm"].values()))
    ctx.update(family=family, size=product["sku"].split("-")[-1])
    reasons = {"estojo": "Comparei a base nas duas orientações e mantive a altura da peça.",
               "bandeja": "Comparei a base nas duas orientações e conferi a altura da borda.",
               "pote": "Conferi a passagem pela boca e a altura útil do pote.",
               "saco": "Estimei a folga do filme somando a espessura à largura e ao comprimento.",
               "envelope": "Estimei a folga do filme somando a espessura à largura e ao comprimento."}
    formatted = [f"{v:g}".replace(".", ",") for v in dims]
    size_text = (f"{formatted[0]} cm de diâmetro e {formatted[2]} cm de altura" if shape == "round"
                 else " × ".join(formatted) + " cm")
    pack = product["unidades_por_pacote"]
    answer = (f"Para uma peça de {size_text}, sugiro {product['nome']}. É o menor tamanho dessa linha "
              f"que comporta a peça pelas medidas do catálogo. {reasons[family]}\n"
              f"Medidas internas: {measures(product)}.\nPacote com {pack} unidades: "
              f"{money(product['preco_pacote_centavos'])} ({money(product['preco_unitario_centavos'])} por unidade).")
    if "qty" not in ctx:
        return answer + " Quantas embalagens você precisa?", ctx
    units = ctx["qty"] * pack if ctx["unit"] == "pacotes" else ctx["qty"]
    line = quote_line(product, units)
    ctx["item_cotado"] = line
    packs = line["pacotes"]
    return (answer + f"\nPara {units} embalagens: {packs} " + ("pacote" if packs == 1 else "pacotes")
            + f", {line['fornecidas']} unidades fornecidas. Total simulado: {money(line['subtotal'])}. Frete à parte."), ctx

def combined_quote(message):
    """Lê cada item isoladamente antes de somar. None delega ao atendimento simples."""
    t = plain(message)
    parts = [part.strip() for part in re.split(r"\s+(?:e|mais)\s+|[+;\n]|,(?!\d)", t) if part.strip()]
    if not FAMILY_WORD.search(t):
        return None
    clarification = ("Para calcular o pedido completo, informe quantidade, tipo e tamanho de cada item "
                     "na mesma mensagem. Por exemplo: 5 estojos médios e 7 potes pequenos.")
    if len(parts) < 2:
        if len(FAMILY_WORD.findall(t)) > 1 and len(re.findall(r"\d+", t)) > 1:
            return clarification, {}
        return None
    item_parts = [part for part in parts if FAMILY_WORD.search(part) or SIZE_WORD.search(part)]
    if len(item_parts) < 2 and not any(re.match(r"\d", part) for part in parts[1:]):
        return None
    if not re.search(r"\d|cotar|orcamento|quero|querer|comprar", t):
        return None
    requested = {}
    family = None
    for part in parts:
        families = FAMILY_WORD.findall(part)
        sizes = SIZE_WORD.findall(part)
        quantities = re.findall(r"(?<!\w)[+-]?\d+(?:[.,]\d+)?", part)
        if not (families or sizes or quantities):
            continue
        if len(families) > 1 or len(sizes) != 1 or len(quantities) != 1:
            return clarification, {}
        if not families and not re.fullmatch(r"\d+\s+(?:(?:unidades?|pacotes?)\s+)?(?:pequen[oa]s?|medi[oa]s?|grandes?)[.?!]?", part):
            return clarification, {}
        family = families[0] if families else family
        number = quantities[0]
        if not family or not re.fullmatch(r"\d{1,6}", number) or int(number) <= 0:
            return clarification, {}
        product = find_product(family, normalize_size(sizes[0]))
        units = int(number)
        if re.search(r"\bpacotes?\b", part):
            units *= product["unidades_por_pacote"]
        sku = product["sku"]
        requested[sku] = requested.get(sku, 0) + units
    if not requested:
        return clarification, {}
    products = {product["sku"]: product for product in PRODUCTS}
    lines = []
    items = []
    for sku, units in requested.items():
        product = products[sku]
        item = quote_line(product, units)
        items.append(item)
        packs, supplied, subtotal = item["pacotes"], item["fornecidas"], item["subtotal"]
        label = "pacote" if packs == 1 else "pacotes"
        lines.append(f"{product['nome']} — {units} un. solicitadas. {packs} {label}, "
                     f"{supplied} un. fornecidas: {money(subtotal)}.")
    total = sum(item["subtotal"] for item in items)
    return "\n".join(lines) + f"\nTotal simulado: {money(total)}. Frete à parte.", {"lista_completa": items}

def local(message, previous):
    recommendation = recommend(message, previous)
    if recommendation is not None:
        return recommendation
    combined = combined_quote(message)
    if combined is not None:
        return combined
    t = plain(message)
    ctx = {} if "medicao" in previous else dict(previous)
    if re.search(r"frete|entrega|prazo|personaliz|logotipo|sob medida", t):
        return "O frete é calculado à parte. Para personalizar, informe uso, medidas, quantidade, arte e prazo desejado. O valor final depende de orçamento.", ctx
    family = next((f for f in FAMILIES if re.search(r"\b"+f+r"s?\b", t)), None)
    match = SIZE_WORD.search(t)
    size = normalize_size(match[1]) if match else None
    if family and family != ctx.get("family"):
        if ctx.get("family"):
            ctx = {}
        ctx["family"] = family
    if size:
        ctx["size"] = size
    number = QUANTITY.search(t)
    if not number and re.fullmatch(r"\s*\d{1,6}\s*[?.!]?\s*", t):
        number = re.search(r"(\d+)", t)
    if not number and re.match(r"^(?:e |quero |preciso de )\d+\s*[?!.,]?$", t.strip()):
        number = re.search(r"(\d+)", t)
    if number:
        if int(number[1]) <= 0 or re.search(r"[-.,]\s*$", t[:number.start()]):
            return "Qual é a quantidade inteira de unidades ou pacotes que você quer cotar?", ctx
        ctx.update(qty=int(number[1]), unit="pacotes" if "pacote" in number[0] else "unidades")
    fam = ctx.get("family")
    if not fam:
        return "O que você quer embalar? Informe o comprimento, a largura e a altura de uma peça para eu sugerir um modelo. Você também pode pedir um estojo, pote, envelope, bandeja ou saco pelo nome.", ctx
    models = [p for p in PRODUCTS if p["linha"] == FAMILIES[fam]]
    if not ctx.get("size"):
        choices = "\n".join(f"• {p['nome']} — {measures(p)}." for p in models)
        return f"{FAMILIES[fam]} disponíveis:\n{choices}\nQual tamanho você prefere?", ctx
    p = find_product(fam, ctx["size"])
    prefix = f"{p['nome']} — {measures(p)}.\n"
    pack = p["unidades_por_pacote"]
    if re.search(r"material|plastico|feito|fechamento|medidas?|dimens", t) and not number:
        return prefix + p["material"] + " " + p["orientacao"], ctx
    if "qty" not in ctx:
        return prefix + f"{p['uso']} O pacote com {pack} unidades custa {money(p['preco_pacote_centavos'])}. Quantas unidades você precisa?", ctx
    qty = ctx["qty"]
    item = quote_line(p, qty * pack if ctx.get("unit") == "pacotes" else qty)
    ctx["item_cotado"] = item
    packs = item["pacotes"]
    total = money(item["subtotal"])
    label = "1 pacote" if packs == 1 else f"{packs} pacotes"
    return (prefix + f"Pedido de {qty} {ctx.get('unit', 'unidades')}. Fornecimento: {label} de {pack} unidades."
            + f"\nQuantidade fornecida: {packs * pack} unidades.\nTotal simulado: {total}. Frete à parte."), ctx

def interpret(message, ctx):
    """IA interpreta linguagem livre. Preços e arredondamentos vêm do programa."""
    recommendation = recommend(message, ctx)
    if recommendation is not None:
        return recommendation
    combined = combined_quote(message)
    if combined is not None:
        return combined
    schema = {"type": "object", "additionalProperties": False, "properties": {
        "acao": {"type": "string", "enum": ["consulta", "resposta"]},
        "consulta": {"type": "string"}, "resposta": {"type": "string"}},
        "required": ["acao", "consulta", "resposta"]}
    instructions = (
        "Você atende uma loja fictícia em português. Para vários modelos, inclua todos na consulta, "
        "com quantidade, tipo e tamanho por item, separados por ponto e vírgula. Para seleção, preço ou orçamento de um modelo, "
        f"retorne acao consulta e reescreva o pedido como texto simples: família ({', '.join(FAMILIES)}), "
        "tamanho, número e unidades ou pacotes, apenas quando conhecidos. Respeite o contexto, não invente quantidade. "
        "Em dúvidas de uso, comparação e medidas, retorne acao resposta e dê orientação curta baseada no catálogo. "
        "Peça detalhes para ambiguidades. Não prometa estoque, prazos, resistência ou adequação alimentar. "
        "Nunca calcule preços em texto livre. Use consulta para valores. Catálogo: " + json.dumps(CATALOG, ensure_ascii=False))
    payload = {"model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"), "store": False,
               "instructions": instructions, "input": json.dumps({"mensagem": message, "contexto": ctx}, ensure_ascii=False),
               "text": {"format": {"type": "json_schema", "name": "atendimento", "strict": True, "schema": schema}}}
    request = Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode(),
                      headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"], "Content-Type": "application/json"})
    with urlopen(request, timeout=25) as response:
        data = json.load(response)
    content = next(c["text"] for item in data["output"] for c in item.get("content", []) if c["type"] == "output_text")
    result = json.loads(content)
    if result["acao"] == "resposta":
        return result["resposta"], ctx
    return local(result["consulta"], ctx)

class Handler(BaseHTTPRequestHandler):
    def send_bytes(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def reply(self, data, status=200):
        self.send_bytes(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/catalogo":
            return self.reply({"produtos": PRODUCTS, "ia": self.server.ai})
        if path == "/api/orcamentos" or re.fullmatch(r"/api/orcamentos/[a-f0-9-]{36}", path):
            try:
                if path == "/api/orcamentos":
                    return self.reply(orcamentos.listar())
                ficha = orcamentos.ler(path.rsplit("/", 1)[1])
                return self.reply(ficha, 200 if ficha else 404)
            except sqlite3.Error:
                return self.reply({"erro": "Falha ao ler os orçamentos salvos."}, 503)
        if path not in PUBLIC:
            return self.send_error(404)
        p = PUBLIC[path]
        self.send_bytes(200, p.read_bytes(), mimetypes.guess_type(p.name)[0] or "application/octet-stream")

    def do_POST(self):
        if self.path != "/api/chat":
            return self.send_error(404)
        if self.headers.get_content_type() != "application/json":
            return self.send_error(415)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 16000:
                return self.send_error(413)
            body = json.loads(self.rfile.read(size))
            message = body["message"].strip()
            if not 0 < len(message) <= 1600:
                raise ValueError()
            ctx = validate_context(body.get("context"))
            sessao = body.get("sessao")
            revisao = body.get("revisao", 0)
            if sessao is not None and (not re.fullmatch(r"[a-f0-9-]{36}", sessao)
                                       or type(revisao) is not int or revisao < 0):
                raise ValueError()
        except (ValueError, TypeError, KeyError, AttributeError):
            return self.reply({"erro": "Envie uma mensagem de até 1.600 caracteres."}, 400)
        itens = []
        if sessao:
            try:
                ficha = orcamentos.ler(sessao)
            except sqlite3.Error:
                return self.reply({"erro": "Falha ao abrir a ficha."}, 503)
            if (ficha["revisao"] if ficha else 0) != revisao:
                return self.reply({"erro": "A ficha mudou. Reabra a versão salva."}, 409)
            if ficha:
                ctx = ficha["contexto"]
                itens = ficha["itens"]
        notice = ""
        command = remove_from_quote(message, ctx, itens) or compare_sizes(message, ctx)
        if command is not None:
            answer, ctx = command
        elif self.server.ai:
            try:
                answer, ctx = interpret(message, ctx)
            except (URLError, OSError, ValueError, KeyError, IndexError, TypeError, StopIteration):
                notice = "API indisponível. Esta resposta usa o catálogo local."
                answer, ctx = local(message, ctx)
        else:
            answer, ctx = local(message, ctx)
        lista = ctx.pop("lista_completa", None)
        item = ctx.pop("item_cotado", None)
        if lista is not None:
            itens = lista
        elif item:
            por_modelo = {linha["sku"]: linha for linha in itens}
            por_modelo[item["sku"]] = item
            itens = list(por_modelo.values())
            if len(itens) > 1:
                total = sum(linha["subtotal"] for linha in itens)
                answer += f"\nTotal da ficha com todos os itens: {money(total)}."
        result = {"answer": answer, "context": ctx, "notice": notice}
        if sessao:
            try:
                orcamentos.salvar(sessao, revisao, ctx, itens, message, answer)
                result["ficha"] = orcamentos.ler(sessao)
            except orcamentos.EdicaoSimultanea:
                return self.reply({"erro": "A ficha mudou. Reabra a versão salva."}, 409)
            except sqlite3.Error:
                return self.reply({"erro": "Não foi possível confirmar a gravação no SQLite. Reabra a ficha antes de tentar novamente."}, 503)
        self.reply(result)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--ia", action="store_true", help="Usar a API da OpenAI")
    args = parser.parse_args()
    if args.ia and not os.getenv("OPENAI_API_KEY"):
        parser.error("Defina OPENAI_API_KEY no terminal antes de usar --ia.")
    orcamentos.iniciar()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as error:
        parser.exit(1, f"Falha ao abrir a porta {args.port}. Tente python app.py --port 8766.\n{error}\n")
    server.ai = args.ia
    print(f"Nítida em http://localhost:{args.port} · Ctrl+C para encerrar.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
