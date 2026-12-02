import pytest

from realgolpe import alertas, analisador, base


# ---------------------------------------------------------------- golpes
@pytest.mark.parametrize("texto", [
    "Banco solicitou dados do cartão, senha ou token",
    "Banco informou compra alta no cartão e pediu dados para cancelar a compra",
    "Banco disse que enviaria motoboy até a casa do cliente para recolher cartão",
    "Recebi mensagem pedindo para usar número do telefone para confirmação",
    "Advogado solicitando valor para liberar valor de ação",
    "Oi mãe, troquei de número, salva esse. Preciso pagar um boleto hoje, faz pra mim?",
    "Te mandei um código por engano, pode me repassar os 6 dígitos?",
    "Para sua segurança instale o aplicativo AnyDesk e me passe o código.",
    "Transfira seu saldo para uma conta segura enquanto resolvemos a fraude.",
    "DETRAN: sua CNH será suspensa. Pague a multa hoje em https://cnh-regulariza.online",
    "Você foi aprovado! O curso obrigatório de integração custa R$ 149 via Pix.",
    "Crédito aprovado mesmo negativado! Pague a taxa de liberação de R$ 300.",
])
def test_golpes_classicos_sao_golpe(texto):
    assert analisador.analisar(texto).veredito == "golpe"


def test_todos_os_exemplos_do_catalogo_sao_ao_menos_atencao():
    for golpe in base.golpes():
        r = analisador.analisar(golpe["exemplo"])
        assert r.veredito in ("golpe", "suspeito", "atencao"), golpe["id"]


def test_preco_muito_baixo_e_suspeito():
    assert analisador.analisar("Preços muito abaixo do valor real do item").veredito in ("suspeito", "golpe")


# ------------------------------------------------------------- legítimos
@pytest.mark.parametrize("texto", [
    "Seu código do WhatsApp: 123-456. Não compartilhe este código com ninguém.",
    "Nunca informe sua senha a ninguém. O banco nunca liga pedindo dados.",
    "Oi mãe, tudo bem? Domingo vamos almoçar aí, levo a sobremesa.",
    "Lembrete: sua consulta é amanhã às 14h. Responda SIM para confirmar presença.",
    "Itaú: compra aprovada de R$ 52,30 no cartão final 1234. Se não reconhecer, acesse o app oficial.",
    "Você recebeu um Pix de R$ 150,00 de JOAO SILVA.",
])
def test_mensagens_legitimas_nao_sao_golpe(texto):
    assert analisador.analisar(texto).veredito in ("sem_sinais", "atencao")


# ------------------------------------------------------------------ links
def test_links():
    assert "link_encurtado" in analisador.analisar_link("https://bit.ly/abc")["problemas"]
    assert "link_falso" in analisador.analisar_link("https://itau-seguranca.xyz/login")["problemas"]
    oficial = analisador.analisar_link("https://www.gov.br/receitafederal")
    assert oficial["oficial"] and not oficial["problemas"]


# --------------------------------------------------------------- estrutura
def test_normalizar_preserva_tamanho():
    texto = "Atenção: sua conexão está ÇÃO ãé"
    assert len(analisador.normalizar(texto)) == len(texto)


def test_segmentos_reconstroem_texto():
    texto = "Urgente! Informe sua senha e o token agora: bit.ly/x"
    r = analisador.analisar(texto)
    assert "".join(p["texto"] for p in r.segmentos()) == texto
    assert any(p["marcado"] for p in r.segmentos())


def test_para_dict_serializavel():
    import json
    json.dumps(analisador.analisar("faz um pix urgente").para_dict(), ensure_ascii=False)


def test_ids_de_golpes_referenciados_existem():
    ids = {g["id"] for g in base.golpes()}
    for s in list(analisador.SINAIS) + list(analisador.SINAIS_LINK.values()):
        assert set(s.golpes) <= ids, s.id
    for c in analisador.COMBOS:
        assert set(c.golpes) <= ids, c.id
        sinais = set(analisador.SINAIS_POR_ID) | set(analisador.SINAIS_LINK)
        for grupo in c.requer:
            assert set(grupo) <= sinais, c.id
    for q in base.carregar_quiz():
        assert q["golpe_id"] is None or q["golpe_id"] in ids


def test_busca_catalogo():
    assert any(g["id"] == "motoboy-cartao" for g in base.buscar_golpes("motoboy"))
    assert all(g["categoria"] == "pix" for g in base.buscar_golpes(categoria="pix"))


def test_interpretar_rss():
    xml = b"""<?xml version="1.0"?><rss><channel>
    <item><title>Novo golpe do Pix preocupa - Jornal X</title><link>https://x.com/a</link>
    <pubDate>Mon, 30 Nov 2026 10:00:00 GMT</pubDate><source url="https://x.com">Jornal X</source></item>
    </channel></rss>"""
    itens = alertas.interpretar_rss(xml)
    assert itens[0]["titulo"] == "Novo golpe do Pix preocupa"
    assert itens[0]["fonte"] == "Jornal X"


# --------------------------------------------------------------------- app
@pytest.fixture
def cliente(monkeypatch):
    monkeypatch.setenv("REAL_OU_GOLPE_OFFLINE", "1")
    from app import criar_app
    return criar_app().test_client()


@pytest.mark.parametrize("rota", ["/", "/golpes", "/golpes?q=pix", "/golpes/falso-advogado", "/dicas", "/quiz", "/alertas", "/sobre"])
def test_paginas(cliente, rota):
    assert cliente.get(rota).status_code == 200


def test_pagina_inexistente(cliente):
    assert cliente.get("/golpes/nao-existe").status_code == 404


def test_post_verificar(cliente):
    resp = cliente.post("/", data={"texto": "Oi pai, troquei de número, faz um Pix urgente?"})
    assert resp.status_code == 200
    assert "É GOLPE" in resp.get_data(as_text=True)


def test_api(cliente):
    resp = cliente.post("/api/verificar", json={"texto": "Informe sua senha e token"})
    assert resp.get_json()["veredito"] == "golpe"
    assert cliente.post("/api/verificar", json={}).status_code == 400
    assert len(cliente.get("/api/golpes").get_json()) == len(base.golpes())


# ------------------------------------------- golpes das fontes TJSC/UFRJ/Sicredi
@pytest.mark.parametrize("texto", [
    "Descobriram um bug do Pix! Manda qualquer valor pra essa chave que volta em dobro.",
    "Suporte WhatsApp: redefina sua verificação em duas etapas neste link para não ser banido.",
    "Funcionário do banco ligou oferecendo cadastrar minha chave Pix e pediu um Pix de teste",
    "Falo do setor de cadastro do seu banco. Confirme seu CPF, o nome da sua mãe e o token que vai aparecer.",
])
def test_golpes_novos(texto):
    assert analisador.analisar(texto).veredito == "golpe"


def test_corrente_com_link_e_suspeita():
    texto = "URGENTE!! Repasse para todos os seus contatos e cadastre seu CPF neste link para ficar isento!"
    assert analisador.analisar(texto).veredito in ("suspeito", "golpe")


def test_estatisticas_tem_fonte():
    for e in base.carregar_catalogo()["estatisticas"]:
        assert e["url"].startswith("https://")


# ----------------------------------------------- ampliação (dez/2026)
@pytest.mark.parametrize("texto", [
    'me mandaram um link falando "ganhei 300$ testa ai e ve se consegue também"',
    "ganhei 300 reais testa ai",
    "caiu 500 conto aqui, entra no link",
    "Recebi um link de um amigo dizendo que ganhou dinheiro",
    "Pago R$ 500 por semana pra você receber umas transferências na sua conta e repassar",
    "Localizamos o dinheiro que você perdeu no golpe, pague a taxa de liberação para receber",
    "CAIXA: seu Bolsa Família foi suspenso, faça o recadastramento no link caixa-beneficio.online",
    "Plataforma nova pagando muito no tigrinho, deposita 30 pelo meu link",
    "Vota na minha sobrinha no concurso? É só confirmar com o código que chega",
    "Eu invadi seu computador. Pague 500 dólares em bitcoin ou vou mandar o vídeo para seus contatos",
    "Seu celular está infectado com vírus, ligue para o suporte técnico 0800 444 1234",
    "Baixe o WhatsApp Gold pelo link e tenha funções exclusivas",
])
def test_golpes_ampliados(texto):
    assert analisador.analisar(texto).veredito == "golpe", texto


@pytest.mark.parametrize("texto", [
    "Ganhei 300 reais de aumento no trabalho, vamos comemorar sábado?",
    "Comprei os ingressos do cinema pelo app, já estão no seu e-mail.",
    "Te mandei o link da reunião de amanhã às 10h.",
    "Paguei a conta de luz pelo app do banco.",
    "Mãe, consegui! Passei no concurso, te ligo mais tarde.",
    "Vou levar o presente da Ana no sábado.",
    "Meu chip novo chegou, já ativei.",
    "Vamos votar na reunião de condomínio na quinta.",
])
def test_legitimos_ampliados(texto):
    assert analisador.analisar(texto).veredito == "sem_sinais", texto


def test_nenhum_exemplo_do_catalogo_passa_sem_sinais():
    for g in base.golpes():
        assert analisador.analisar(g["exemplo"]).veredito != "sem_sinais", g["id"]


# ------------------------------------------------- publicação na Vercel
def test_app_sobe_sem_a_pasta_public(monkeypatch, tmp_path):
    """Na Vercel, public/ não vai junto com a função: o app precisa subir mesmo assim."""
    import app as modulo
    monkeypatch.setenv("REAL_OU_GOLPE_OFFLINE", "1")
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "abc123def456")
    assert modulo.versao_do_css(str(tmp_path / "nao-existe")) == "abc123def4"
    original = modulo.Flask

    def flask_sem_public(*args, **kwargs):
        kwargs["static_folder"] = str(tmp_path / "nao-existe")
        return original(*args, **kwargs)

    monkeypatch.setattr(modulo, "Flask", flask_sem_public)
    cliente = modulo.criar_app().test_client()
    resp = cliente.get("/")
    assert resp.status_code == 200
    assert "style.css?v=abc123def4" in resp.get_data(as_text=True)
