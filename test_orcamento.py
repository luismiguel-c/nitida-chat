import unittest

import app


class OrcamentoComposto(unittest.TestCase):
    def test_dois_modelos_depois_de_pedido_simples(self):
        _, anterior = app.local("30 potes médios", {})
        pedido = "e se eu querer 5 estojos de encaixe medio e 7 pote de rosca pequena"
        for atendimento in (app.local, app.interpret):
            resposta, _ = atendimento(pedido, anterior)
            self.assertIn("Estojo de encaixe médio — 5 un. solicitadas. 1 pacote, 25 un. fornecidas: R$ 110,00", resposta)
            self.assertIn("Pote de rosca pequeno — 7 un. solicitadas. 1 pacote, 50 un. fornecidas: R$ 80,00", resposta)
            self.assertIn("Total simulado: R$ 190,00", resposta)

    def test_soma_mesmo_modelo_antes_do_arredondamento(self):
        resposta, _ = app.local("10 potes médios e 15 potes médios", {})
        self.assertIn("25 un. solicitadas. 1 pacote", resposta)

    def test_quantidades_em_pacotes_e_unidades(self):
        resposta, _ = app.local("2 pacotes de potes pequenos e 26 estojos médios", {})
        self.assertIn("R$ 380,00", resposta)

    def test_item_incompleto_nao_gera_total_parcial(self):
        resposta, _ = app.local("5 estojos médios e 7 potes", {})
        self.assertIn("informe quantidade, tipo e tamanho", resposta)
        self.assertNotIn("Total simulado", resposta)

    def test_pedido_simples_com_continuacao(self):
        _, contexto = app.local("30 potes médios", {})
        resposta, _ = app.local("E 31?", contexto)
        self.assertIn("Total simulado: R$ 171,00", resposta)
