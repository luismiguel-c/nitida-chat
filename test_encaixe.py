import unittest

import app


class RecomendacaoPorMedidas(unittest.TestCase):
    def test_recomenda_e_cota_nos_dois_modos(self):
        for atender in (app.local, app.interpret):
            resposta, ctx = atender("Tenho 30 adaptadores de 12 × 8 × 3 cm. Qual embalagem cabe?", {})
            self.assertIn("16 cm", resposta)
            item = ctx["item_cotado"]
            self.assertEqual(item["sku"], "estojo-encaixe-medio")
            self.assertEqual((item["solicitadas"], item["pacotes"], item["fornecidas"], item["subtotal"]),
                             (30, 2, 50, 22000))

    def test_medidas_separadas_da_quantidade(self):
        resposta, ctx = app.local("Adaptador de 80mmx12cmx2,5cm", {})
        self.assertIn("R$ 110,00", resposta)
        self.assertNotIn("item_cotado", ctx)
        _, ctx = app.local("Preciso de 51 embalagens", app.validate_context(ctx))
        self.assertEqual(ctx["item_cotado"]["subtotal"], 33000)

    def test_pergunta_so_a_medida_que_falta(self):
        _, ctx = app.local("Quero embalar 30 adaptadores", {})
        resposta, ctx = app.local("12 por 8 cm", app.validate_context(ctx))
        self.assertIn("altura", resposta)
        self.assertNotIn("item_cotado", ctx)
        _, ctx = app.local("30 mm", app.validate_context(ctx))
        self.assertEqual(ctx["item_cotado"]["subtotal"], 22000)

    def test_cilindro_e_base_retangular_pela_boca(self):
        _, ctx = app.local("Peça cilíndrica com diâmetro de 4 cm", {})
        _, ctx = app.local("altura de 5 cm", app.validate_context(ctx))
        self.assertEqual((ctx["family"], ctx["size"]), ("pote", "pequeno"))
        _, ctx = app.local("Quero um pote para uma peça de 4 x 4 x 5 cm", {})
        self.assertEqual((ctx["family"], ctx["size"]), ("pote", "medio"))

    def test_uso_e_espessura(self):
        for msg, family, size in [
            ("Expor um acessório de 10 x 7 x 1 cm na vitrine", "bandeja", "pequeno"),
            ("Cartela de adesivos com 12 x 8 x 0,2 cm", "envelope", "medio"),
            ("Camiseta dobrada de 14 x 9 x 2 cm", "saco", "medio"),
            ("Peça de 30 x 20 x 1 cm", "envelope", "grande"),
        ]:
            with self.subTest(msg=msg):
                _, ctx = app.local(msg, {})
                self.assertEqual((ctx["family"], ctx["size"]), (family, size))

    def test_nao_cota_se_fora_do_catalogo_ou_medida_invalida(self):
        for msg in ("Produto de 100 x 100 x 100 cm para 50 unidades",
                    "Adaptador de -3 x 5 x 2 cm", "Adaptador de 5 x 2 x 1 polegadas"):
            resposta, ctx = app.local(msg, {})
            self.assertNotIn("item_cotado", ctx)
            self.assertNotIn("sugiro", resposta)

    def test_outro_produto_nao_herda_quantidade_do_ultimo_orcamento(self):
        _, anterior = app.local("51 potes pequenos", {})
        _, ctx = app.local("Sabonete de 8 x 5 x 2 cm", app.validate_context(anterior))
        self.assertNotIn("qty", ctx)
        self.assertNotIn("item_cotado", ctx)

    def test_conjunto_pede_medidas_agrupadas(self):
        _, ctx = app.local("Colocar 3 peças por embalagem, cada uma mede 8 x 5 x 2 cm", {})
        self.assertNotIn("item_cotado", ctx)
        self.assertIn("medicao", ctx)
        _, ctx = app.local("10 x 6 x 3 cm, são 30 conjuntos", app.validate_context(ctx))
        self.assertEqual(ctx["item_cotado"]["solicitadas"], 30)
