# Nítida · Chat de embalagens

No terminal da pasta:
python app.py


Abra **http://localhost:8765**. Para encerrar, pressione **Ctrl+C** no terminal que iniciou o programa. Requer Python 3.9 ou superior. O modo local usa a biblioteca padrão e funciona offline. Se preferir outra porta, execute `python app.py --port 8766` e abra `http://localhost:8766`.

## Experimentar

Pergunte “Quanto ficam 30 potes médios?” e depois “E 31?”. O segundo pedido usa dois pacotes e fornece 60 unidades por R$ 171,00. Experimente também “Quero um estojo para uma peça de 12 x 8 x 3 cm”. Informe as medidas na ordem comprimento, largura e altura.

Para escolher pelo conteúdo, experimente “Tenho 30 adaptadores de 12 × 8 × 3 cm. Qual embalagem cabe?”. O chat sugere o estojo médio e calcula dois pacotes de 25 por R$ 220,00 no total. Se você informar só as medidas, ele mostra o preço do pacote e pede a quantidade antes de preencher a ficha.

O cálculo considera uma peça por embalagem. Meça a peça na posição de uso e inclua qualquer proteção que vá dentro. Para peças cilíndricas, informe diâmetro e altura. Nos sacos e envelopes, o encaixe é uma estimativa que leva a espessura em conta. A recomendação funciona também no modo local.

## Fichas salvas

O primeiro orçamento calculado aparece na ficha ao lado do chat. Um pedido com vários modelos define a lista completa. Ao cotar um modelo isoladamente, o sistema atualiza esse modelo ou o acrescenta à ficha. Inicie uma cotação independente com **Novo orçamento**.

Ao voltar pelo mesmo navegador e endereço, a página reabre a última sessão. Use **Abrir orçamento salvo** para consultar orçamentos anteriores e continuar a conversa. O servidor guarda mensagens, contexto e os preços cotados no arquivo **orcamentos.sqlite3**, ao lado de **app.py**. Esse arquivo é criado automaticamente. As fichas pertencem a esta instalação local e ficam disponíveis na lista a quem usa o aplicativo localmente.

## IA opcional

O modo local funciona por regras. Para interpretação de linguagem livre, use a API da OpenAI. É necessário ter uma chave com acesso à API e cobrança habilitada. Neste modo, mensagens, contexto e catálogo são enviados à API. No PowerShell do VS Code, encerre o servidor local e execute:

```powershell
$chave = Read-Host "Chave de API" -AsSecureString
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new("", $chave).Password
python app.py --ia
```

A configuração vale para esse terminal. O modelo padrão é `gpt-4.1-mini`. A variável `OPENAI_MODEL` aceita outro modelo compatível com saídas estruturadas na Responses API. Se a chamada falhar, o chat informa a falha e consulta as regras locais. O servidor calcula os orçamentos em centavos e arredonda para pacotes completos.

## Arquivos

- `app.py` serve o site em loopback e atende `/api/chat` e `/api/catalogo`.
- `encaixe.py` interpreta as medidas e verifica o encaixe de cada formato de embalagem.
- `catalogo.json` fornece nomes, materiais, medidas, quantidades e preços da loja fictícia. Reinicie o servidor após editar os dados.
- `web/` contém a interface, as imagens e a edição em PDF do catálogo. Ao revisar os dados, atualize também o PDF se quiser distribuir a nova edição.
