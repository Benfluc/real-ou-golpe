# 🛡️ Real ou Golpe?

Aplicação em Python (Flask) para identificar golpes e fraudes, no estilo do *Fato ou Fake*.
Ela reúne os principais golpes do Brasil em um só lugar e analisa mensagens suspeitas.

## O que tem

| Página | O que faz |
|---|---|
| **Verificar** (`/`) | A pessoa cola a mensagem (ou descreve a ligação) e recebe o veredito **É GOLPE / MUITO SUSPEITO / ATENÇÃO / NENHUM SINAL CONHECIDO**, um nível de risco de 0 a 100, os trechos destacados, a explicação de cada sinal, o que fazer e os golpes parecidos. |
| **Golpes** (`/golpes`) | Catálogo com 36 golpes em 9 categorias, com busca e filtro. Cada golpe traz: como funciona, sinais de alerta, como se proteger, regra de ouro, exemplo de mensagem e fontes. |
| **Dicas** (`/dicas`) | Regras de ouro, dicas por situação (WhatsApp e família, bancos, links, compras, proteção da conta, idosos) e o passo a passo de “caí num golpe”. |
| **Quiz** (`/quiz`) | Jogo “Real ou Golpe?” com 20 situações, incluindo situações legítimas, para treinar a diferença. |
| **Alertas** (`/alertas`) | Notícias dos últimos 30 dias sobre golpes, buscadas automaticamente no Google Notícias (RSS, sem chave de API, cache de 1 h). |
| **API** | `POST /api/verificar`, `GET /api/golpes?q=&categoria=`, `GET /api/quiz`, `GET /api/alertas`. |

## Como rodar

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py
```
Abra http://127.0.0.1:5000

Pelo terminal:
```bash
python -m realgolpe.cli "Oi mãe, troquei de número, faz um Pix pra mim?"
python -m realgolpe.cli --json "Informe sua senha e o token"
```

Testes:
```bash
python -m pytest -q
```

## Como o verificador decide

O motor (`realgolpe/analisador.py`) é baseado em regras, de propósito: cada alerta pode ser explicado e revisado.

1. O texto é normalizado (minúsculas, sem acentos), mantendo as posições para destacar os trechos.
2. **Sinais** (pedido de senha/token, dados do cartão, motoboy, “conta segura”, acesso remoto, código do WhatsApp, número novo, pedido de Pix, urgência, ameaça, órgão público cobrando, taxa para liberar valor, advogado, prêmio, preço baixo, tarefas, lucro garantido etc.) somam pontos. Alguns sinais usam **contexto**: “senha” só conta se aparecer perto de um verbo de pedido, e negações como “nunca informe sua senha” são ignoradas.
3. **Sinais críticos** bastam para classificar como golpe (ex.: pedir senha, buscar cartão, pedir código de verificação).
4. **Combinações** somam pontos extras (número novo + pedido de dinheiro; advogado + pagamento para liberar; órgão público + link…).
5. **Links** são analisados: encurtadores, terminações incomuns, nome de marca ou órgão em domínio não oficial, IP, http sem “s”.
6. Avisos que parecem legítimos (“acesse o app oficial”, “ligue para o número do verso do cartão”) reduzem um pouco o risco, mas nunca anulam um sinal crítico.

Faixas: crítico ou ≥ 60 → golpe · 30–59 → suspeito · 10–29 → atenção · < 10 → nenhum sinal conhecido.

**Limitações:** como é feito por regras, ele pode deixar passar golpes novos ou escritos de outra forma, e pode marcar como suspeita uma mensagem verdadeira. Não analisa áudio, imagem ou vídeo. “Nenhum sinal conhecido” não significa que a mensagem é verdadeira.

## Como atualizar o conteúdo

Tudo fica em JSON, então dá para editar sem programar:

- `realgolpe/dados/golpes.json` — catálogo e categorias
- `realgolpe/dados/dicas.json` — dicas e “caí num golpe”
- `realgolpe/dados/quiz.json` — perguntas do quiz

Para criar uma regra nova, acrescente um `Sinal(...)` em `SINAIS` ou um `Combo(...)` em `COMBOS` no `analisador.py` e um caso em `tests/test_analisador.py`.

Variáveis de ambiente: `PORT` (padrão 5000), `FLASK_DEBUG=1`, `REAL_OU_GOLPE_OFFLINE=1` (desliga a busca de notícias).

## Publicar na Vercel

1. Importe o repositório na Vercel (o framework **Flask** é detectado pelo `app.py` com a variável `app`).
2. Os arquivos estáticos ficam em `public/` porque a Vercel os entrega pela CDN — não pela pasta `static` do Flask.
3. Para o site ser público, em **Settings → Deployment Protection** deixe **Vercel Authentication** desativada (ou restrita a *Preview*) e compartilhe o endereço de **produção** (`nome-do-projeto.vercel.app`), não o endereço de um deploy específico.

## Estrutura

```
real-ou-golpe/
├── app.py                 # rotas Flask + API
├── requirements.txt
├── realgolpe/
│   ├── analisador.py      # motor de detecção
│   ├── base.py            # leitura e busca do catálogo
│   ├── alertas.py         # notícias via RSS
│   ├── cli.py             # versão de terminal
│   └── dados/             # golpes.json, dicas.json, quiz.json
├── templates/             # páginas (Jinja2)
├── public/static/style.css  # CSS (servido pela CDN na Vercel)
└── tests/
```

> Ferramenta educativa. Na dúvida, confirme sempre por um canal oficial que você mesmo procurou.
