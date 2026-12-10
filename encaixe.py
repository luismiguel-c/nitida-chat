"""Medidas do conteúdo em cm; a terceira dimensão é a altura na posição de uso."""
import math
import re

VALUE = r"-?\d+(?:[.,]\d+)?"
UNIT = r"(?:mm|cm|m)(?=$|[^a-z]|x\s*-?\d)"
PART = rf"({VALUE})\s*({UNIT})?"
SEPARATOR = r"\s*(?:[x×]|\bpor\b)\s*"
BOX = re.compile(rf"(?<![\d.,]){PART}{SEPARATOR}{PART}(?:{SEPARATOR}{PART})?")
LABEL = r"(?:comprimento|largura|altura|espessura|diametro|profundidade)"
LABELED = re.compile(rf"\b({LABEL})\s*(?:(?:de|e)\s+|[:=]\s*)?{PART}|{PART}\s*(?:de\s+)?({LABEL})\b")
SCALE = {"mm": 0.1, "cm": 1, "m": 100}


def cm(number, unit):
    return round(float(number.replace(",", ".")) * SCALE[unit or "cm"], 7)


def dimensions(text):
    """Devolve medidas, formato e texto restante para não contar medidas como peças."""
    for name, abbreviation in (("milimetros?", "mm"), ("centimetros?", "cm"), ("metros?", "m")):
        text = re.sub(rf"\b{name}\b", abbreviation, text)
    match = BOX.search(text)
    if match:
        parts = list(zip(match.groups()[::2], match.groups()[1::2]))
        default = next((u for n, u in reversed(parts) if u), "cm")
        values = [cm(n, u or default) for n, u in parts if n]
        rest = text[:match.start()] + " " + text[match.end():]
        if len(values) == 2 and re.search(r"\b(?:diametro|cilindric[oa])\b", text):
            return [values[0], values[0], values[1]], "round", rest
        if len(values) == 2:
            extra, _, remaining = dimensions(rest) if not BOX.search(rest) else ([], None, rest)
            if len(extra) == 3 and extra[2] is not None:
                return [*values, extra[2]], "rect", remaining
        return values, "rect", rest
    fields = {}
    def collect(m):
        label, n, u, n2, u2, label2 = m.groups()
        fields[label or label2] = (n or n2, u or u2)
        return " "
    rest = LABELED.sub(collect, text)
    if fields:
        default = next((u for n, u in fields.values() if u), "cm")
        vals = {k: cm(n, u or default) for k, (n, u) in fields.items()}
        if "diametro" in vals:
            return [vals["diametro"], vals["diametro"], vals.get("altura")], "round", rest
        return [vals.get("comprimento", vals.get("profundidade")), vals.get("largura"),
                vals.get("altura", vals.get("espessura"))], "rect", rest
    return [], "rect", rest


def fits(product, dims, shape):
    length, width, height = dims
    spec = product["medidas_internas_cm"]
    family = product["sku"].split("-")[0]
    if family == "pote":
        opening = length if shape == "round" else math.hypot(length, width)
        return opening <= spec["diâmetro da boca"] and height <= spec["altura útil"]
    if family in ("estojo", "bandeja"):
        a, b = sorted((spec["comprimento"], spec["largura"]))
        return min(length,width) <= a and max(length,width) <= b and height <= spec["altura"]
    # Filme plano, sem sanfona. Reserva a espessura nas duas direções.
    a, b = sorted(spec.values())
    return min(length,width) + height < a and max(length,width) + height < b


USES = [
    ("bandeja", r"expor|exposicao|exibicao|mostruario|vitrine"),
    ("estojo", r"fragil|protecao rigida|proteger|brinco|joia|cabo|adaptador|ferramenta"),
    ("pote", r"micanga|botoes|botao|ilhos|carretel|lantejoula"),
    ("envelope", r"adesivo|etiqueta|lenco|ziper"),
    ("saco", r"camiseta|tecido|caderneta|cartao|cartoes|folheto"),
]


def preferred(text, previous=None):
    for family, terms in USES:
        if re.search(terms, text):
            return family
    return previous
