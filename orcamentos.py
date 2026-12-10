"""Persistência local de fichas e conversas. Valores monetários em centavos."""
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

BANCO = Path(os.getenv("NITIDA_DB") or Path(__file__).with_name("orcamentos.sqlite3"))


def iniciar():
    with closing(sqlite3.connect(BANCO)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS orcamentos (
            numero INTEGER PRIMARY KEY, sessao TEXT UNIQUE NOT NULL,
            revisao INTEGER NOT NULL, atualizado TEXT NOT NULL,
            contexto TEXT NOT NULL, itens TEXT NOT NULL, total INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS mensagens (
            sessao TEXT NOT NULL, revisao INTEGER NOT NULL,
            pergunta TEXT NOT NULL, resposta TEXT NOT NULL,
            PRIMARY KEY(sessao, revisao)
        )""")


def ler(sessao):
    with closing(sqlite3.connect(BANCO)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        row = db.execute("SELECT * FROM orcamentos WHERE sessao=?", (sessao,)).fetchone()
        if row is None:
            return None
        ficha = dict(row)
        ficha["itens"] = json.loads(ficha["itens"])
        ficha["contexto"] = json.loads(ficha["contexto"])
        ficha["mensagens"] = [dict(r) for r in db.execute(
            "SELECT pergunta, resposta FROM mensagens WHERE sessao=? ORDER BY revisao", (sessao,))]
        return ficha


def listar():
    with closing(sqlite3.connect(BANCO)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("""SELECT numero, sessao, atualizado, total
            FROM orcamentos WHERE itens != '[]' ORDER BY atualizado DESC, numero DESC""")]


class EdicaoSimultanea(Exception):
    pass


def salvar(sessao, revisao, contexto, itens, pergunta, resposta):
    total = sum(item["subtotal"] for item in itens)
    agora = datetime.now(timezone.utc).isoformat()
    with closing(sqlite3.connect(BANCO)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT revisao FROM orcamentos WHERE sessao=?", (sessao,)).fetchone()
        if (row[0] if row else 0) != revisao:
            raise EdicaoSimultanea()
        db.execute("""INSERT INTO orcamentos(sessao,revisao,atualizado,contexto,itens,total)
            VALUES(?,?,?,?,?,?) ON CONFLICT(sessao) DO UPDATE SET revisao=excluded.revisao,
            atualizado=excluded.atualizado,contexto=excluded.contexto,itens=excluded.itens,total=excluded.total""",
            (sessao, revisao+1, agora, json.dumps(contexto), json.dumps(itens), total))
        db.execute("INSERT INTO mensagens VALUES(?,?,?,?)", (sessao, revisao+1, pergunta, resposta))
