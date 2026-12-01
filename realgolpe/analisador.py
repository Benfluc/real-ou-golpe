"""Analisador de mensagens do Real ou Golpe?

Motor baseado em regras (heurísticas explicáveis): procura na mensagem os sinais
que aparecem nos golpes mais comuns no Brasil, soma pesos, aplica combinações
de sinais e devolve um veredito com a explicação de cada ponto encontrado.

Não usa aprendizado de máquina de propósito: cada alerta mostrado à pessoa
pode ser explicado ("encontramos um pedido de senha"), e as regras podem ser
revisadas por quem conhece o assunto.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from . import base

LIMITE_CARACTERES = 5000

# ---------------------------------------------------------------------------
# Normalização: minúsculas e sem acentos, preservando o tamanho do texto
# (cada caractere vira exatamente um caractere), para que as posições
# encontradas possam ser destacadas no texto original.
# ---------------------------------------------------------------------------


def normalizar(texto: str) -> str:
    saida = []
    for ch in texto:
        decomposto = unicodedata.normalize("NFKD", ch)
        base_ch = "".join(c for c in decomposto if not unicodedata.combining(c)) or ch
        saida.append(base_ch.lower()[0])
    return "".join(saida)


_NEGACAO = re.compile(r"\b(nunca|nao|jamais|nem|ninguem)\b(\s+\w+){0,2}\s*$")


def _negado(texto: str, inicio: int) -> bool:
    """True se a palavra em `inicio` vem logo depois de uma negação ("nunca informe")."""
    return bool(_NEGACAO.search(texto[max(0, inicio - 25):inicio]))


# ---------------------------------------------------------------------------
# Definição dos sinais
# ---------------------------------------------------------------------------

ACAO_PEDIR = (
    r"\b(informe|informar|informa|envie|enviar|envia|mande|mandar|manda|passe|passar|passa|"
    r"digite|digitar|digita|confirme|confirmar|confirma|forneca|fornecer|fornece|repasse|"
    r"repassar|repassa|preencha|preencher|valide|validar|cadastre|cadastrar|atualize|atualizar|"
    r"solicitamos|precisamos|preciso|necessario|compartilhe|compartilhar|"
    r"pediu|pede|pedem|pedindo|pedir|pediram|solicitou|solicita|solicitando|solicitaram|queria|querem|perguntou|"
    r"qual (e|eh) (a |o )?(sua |seu )?|me (fala|diz|diga))\b"
)


# Valores em dinheiro escritos de jeitos informais: R$ 300, 300 reais, 300$, 300 conto, 2 mil, 1k...
DINHEIRO = (
    r"(r\$ ?\d[\d.,]*( ?mil)?|\$ ?\d[\d.,]*|\b\d[\d.,]* ?(\$|reais|real|conto|contos|pila|pilas|mil|k)(?!\w)|\b(mil|cem|duzentos|trezentos|quinhentos) reais\b)"
)


@dataclass(frozen=True)
class Sinal:
    id: str
    titulo: str
    explicacao: str
    recomendacao: str
    peso: int
    padroes: tuple[str, ...] = ()
    contexto: str | None = None
    janela: int = 80
    critico: bool = False
    golpes: tuple[str, ...] = ()
    checa_negacao: bool = True


SINAIS: tuple[Sinal, ...] = (
    Sinal(
        id="credenciais",
        titulo="Pede senha, token ou código de segurança",
        explicacao="Bancos e empresas sérias nunca pedem senha, token, código de segurança ou CVV por mensagem, ligação ou link.",
        recomendacao="Não informe nenhuma senha ou código. Se a mensagem diz ser do banco, ligue você mesmo para o número do verso do cartão.",
        peso=60,
        padroes=(
            r"\bsenhas?\b", r"\btoken\b", r"\bcodigo de (seguranca|acesso|autorizacao)\b",
            r"\bchave de seguranca\b", r"\bassinatura (eletronica|digital)\b", r"\bcv[vc]\b",
            r"\bcodigo (de )?(3|tres) digitos\b", r"\bcodigo (que esta |que fica |do )?(no )?verso\b",
        ),
        contexto=ACAO_PEDIR,
        janela=100,
        critico=True,
        golpes=("falsa-central", "compra-nao-reconhecida", "phishing-banco", "confirmacao-de-dados"),
    ),
    Sinal(
        id="dados_cartao",
        titulo="Pede dados do cartão",
        explicacao="Número completo, validade e código do cartão só são digitados por você, em lojas e apps que você mesmo escolheu.",
        recomendacao="Não envie dados do cartão. Para cancelar uma compra, use o app do banco ou o número do verso do cartão.",
        peso=45,
        padroes=(
            r"\b(numero|dados|validade|foto) do (seu )?cartao\b", r"\bdata de validade\b", r"\bnumero (completo )?do cartao\b",
            r"\bdados\b[^.!?\n]{0,30}\b(cancelar|cancelamento|estornar|estorno|bloquear|desbloquear)\b",
        ),
        contexto=ACAO_PEDIR,
        janela=60,
        critico=True,
        golpes=("compra-nao-reconhecida", "falso-comprador-marketplace"),
    ),
    Sinal(
        id="motoboy",
        titulo="Alguém vai buscar o seu cartão",
        explicacao="Nenhum banco manda motoboy, portador ou funcionário buscar cartão na casa do cliente.",
        recomendacao="Não entregue o cartão a ninguém. Bloqueie pelo app e destrua você mesmo, cortando também o chip.",
        peso=60,
        padroes=(
            r"\b(motoboy|motoqueiro|portador|funcionario|agente|tecnico|representante|entregador|mensageiro)\b",
            r"\b(corte|cortar|cortado) (o )?(seu )?cartao\b",
        ),
        contexto=(
            r"\b(buscar|busca|retirar|retira|recolher|recolhe|pegar|pega|coletar|coleta|levar|leva)\b[^.!?\n]{0,40}\bcart(ao|oes)\b"
            r"|\bcart(ao|oes)\b[^.!?\n]{0,40}\b(buscar|retirar|recolher|pegar|coletar|recolhido)\b"
            r"|\bsem (danificar|estragar) o chip\b"
        ),
        janela=140,
        critico=True,
        golpes=("motoboy-cartao",),
    ),
    Sinal(
        id="conta_segura",
        titulo="Pede transferência para ‘conta segura’, teste ou estorno",
        explicacao="Banco não pede que você transfira dinheiro para proteger a conta, faça ‘Pix de teste’ ou um estorno para resolver um problema.",
        recomendacao="Não transfira nada. Encerre o contato e fale com o banco pelo app ou pelo número do verso do cartão.",
        peso=55,
        padroes=(
            r"\bconta (segura|de seguranca|protegida|teste|reserva|transitoria)\b",
            r"\b(transferir|transfira|transfere|mover|movimentar|passar)\b[^.!?\n]{0,40}\b(proteger|protecao|seguranca)\b",
            r"\bpix (de )?teste\b",
            r"\b(faca|fazer|realize|realizar) (um |o )?estorno\b",
        ),
        critico=True,
        golpes=("falsa-central",),
    ),
    Sinal(
        id="acesso_remoto",
        titulo="Pede para instalar aplicativo ou compartilhar a tela",
        explicacao="Programas de acesso remoto (AnyDesk, TeamViewer, ‘módulos de segurança’) deixam o golpista controlar seu celular — é o golpe da mão fantasma.",
        recomendacao="Não instale nada. Se já instalou, desligue a internet, desinstale o app e avise o banco.",
        peso=55,
        padroes=(
            r"\b(anydesk|teamviewer|rustdesk|airdroid|quicksupport|ultraviewer)\b",
            r"\bacesso remoto\b",
            r"\b(baixe|baixar|baixa|instale|instalar|instala)\b[^.!?\n]{0,40}\b(aplicativo|app|programa|modulo|plugin|apk|arquivo)\b",
            r"\b(compartilh(e|ar|a)|espelh(e|ar|a)) (a |sua )?tela\b",
            r"\.apk\b",
        ),
        critico=True,
        golpes=("mao-fantasma",),
    ),
    Sinal(
        id="codigo_verificacao",
        titulo="Pede o código que chegou por SMS ou WhatsApp",
        explicacao="O código de verificação serve para ativar o seu WhatsApp ou a sua conta em outro aparelho. Quem pede esse código quer roubar sua conta.",
        recomendacao="Nunca repasse códigos. Ative a confirmação em duas etapas do WhatsApp.",
        peso=60,
        padroes=(
            r"\bcodigo\b[^.!?\n]{0,40}\b(6|seis) (digitos|numeros)\b",
            r"\b(6|seis) (digitos|numeros)\b",
            r"\bcodigo (de )?(verificacao|confirmacao|ativacao|validacao)\b",
            r"\b(enviei|mandei|chegou|caiu|foi)\b[^.!?\n]{0,30}\bcodigo\b",
            r"\bcodigo\b[^.!?\n]{0,20}\b(que )?(chega|chegar|chegou|vai chegar|recebe|receber|recebeu|aparece|aparecer)\b",
            r"\bcodigo\b[^.!?\n]{0,30}\b(sms|whats|whatsapp|zap)\b",
            r"\b(numero|codigo)\b[^.!?\n]{0,30}\b(para|pra) (confirmacao|confirmar|verificacao|validar|validacao|ativar|ativacao)\b",
        ),
        contexto=ACAO_PEDIR + r"|\b(engano|errado|sem querer|repassa|me envia|me manda|me passa)\b",
        janela=80,
        critico=True,
        golpes=("whatsapp-clonado",),
    ),
    Sinal(
        id="numero_novo",
        titulo="Diz que trocou de número ou de celular",
        explicacao="‘Troquei de número’ é a abertura do golpe do falso parente/amigo. A foto de perfil pode ter sido copiada das redes sociais.",
        recomendacao="Não confie só na foto: veja se o contato está salvo, se há histórico de conversa e ligue para o número antigo da pessoa.",
        peso=30,
        padroes=(
            r"\b(troquei|mudei|trocou) (de |o |meu )?(numero|celular|chip|telefone|zap|whats)\b",
            r"\bnumero novo\b", r"\bnovo numero\b",
            r"\b(celular|telefone|aparelho) (quebrou|caiu|foi roubado|estragou|deu problema|molhou)\b",
            r"\bsalva (esse|este|o|meu) (numero|contato)\b",
            r"\b(apaga|exclui) (o|aquele|meu) (numero|contato) (antigo|velho)\b",
            r"\b(usando|to com|estou com) (um )?(celular|telefone|numero) (emprestado|provisorio|de um amigo)\b",
        ),
        golpes=("numero-novo", "voz-clonada"),
    ),
    Sinal(
        id="pede_dinheiro",
        titulo="Pede Pix, transferência ou pagamento",
        explicacao="Pedidos de dinheiro por mensagem são o objetivo final da maioria dos golpes.",
        recomendacao="Antes de pagar, confirme com a pessoa ou empresa por um canal que você já conhece. Leia o nome de quem vai receber.",
        peso=20,
        padroes=(
            r"\b(faz|faca|fazer|manda|mande|envia|envie|transfere|transfira|paga|pague|pagar|quitar|deposita|deposite|realize|efetue|pedindo|pediu|pede|pedir|solicitando|solicitou)\b[^.!?\n]{0,30}\b(pix|boleto|transferencia|deposito|pagamento|valor|conta|frete|taxa|dinheiro)\b",
            r"\bme empresta\b", r"\bpreciso (de )?(um |uma )?(dinheiro|grana|pix|ajuda financeira)\b",
            r"\b(depois|amanha|semana que vem) (eu )?te (devolvo|pago)\b",
            r"\bchave pix\b", r"\b(no|via|pelo|por) pix\b",
        ),
        golpes=("numero-novo",),
    ),
    Sinal(
        id="urgencia",
        titulo="Cria urgência",
        explicacao="Pressa é a principal ferramenta do golpista: ela impede você de pensar e de confirmar a história.",
        recomendacao="Pare e respire. Nenhum problema real precisa ser resolvido em minutos por mensagem.",
        peso=12,
        padroes=(
            r"\burgente\b", r"\burgencia\b", r"\bimediatamente\b", r"\bagora mesmo\b",
            r"\bem ate \d+ ?(h|hs|horas?|minutos?|min)\b", r"\bnas proximas \d+ ?(h|horas?)\b",
            r"\bultimo (dia|aviso)\b", r"\bultima chance\b", r"\b(hoje ainda|ainda hoje)\b",
            r"\bprazo (final|encerra)\b", r"\bso (hoje|ate hoje)\b", r"\bo mais rapido possivel\b",
            r"\bnao (pode|da para|da pra) esperar\b", r"\b(valido|pagamento|pague|pagar|desconto) ate hoje\b",
            r"\bantes que (acabe|saia do ar|o governo|proibam|tirem|esgote)\b",
            r"\b(corre|corram|corra) (que|antes|logo|ai)\b", r"\bultimas? (vagas|unidades|horas)\b", r"\b(evite|para evitar) (o |a )?(bloqueio|suspensao|cancelamento|cassacao|desligamento|corte)\b", r"\btem que ser (agora|hoje|ja)\b",
        ),
        checa_negacao=False,
    ),
    Sinal(
        id="ameaca",
        titulo="Ameaça de bloqueio, suspensão ou punição",
        explicacao="Mensagens que ameaçam bloquear conta, CPF, CNH ou benefício usam o medo para fazer você agir sem pensar.",
        recomendacao="Consulte a situação diretamente no app ou site oficial, digitando o endereço você mesmo.",
        peso=18,
        padroes=(
            r"\b(conta|cartao|cpf|cnh|beneficio|whatsapp|chave pix|aposentadoria|titulo)\b[^.!?\n]{0,30}\b(sera|serao|vai ser|foi|esta|sendo|sera)\b[^.!?\n]{0,15}\b(bloquead[oa]|suspens[oa]|cancelad[oa]|cassad[oa]|desativad[oa]|encerrad[oa]|irregular|restrit[oa])\b",
            r"\b(bloqueio|suspensao|cassacao|cancelamento|processo de suspensao) (d[oa] |de )?(sua |seu )?(conta|cartao|cpf|cnh|beneficio|habilitacao)\b",
            r"\bnome (sera )?(negativado|sujo|protestado)\b", r"\bprotesto\b",
            r"\bmandado de (prisao|busca)\b", r"\bprocesso (aberto|sera aberto)\b",
        ),
        golpes=("cnh-multa", "receita-federal", "phishing-banco", "falsa-cobranca-judicial"),
    ),
    Sinal(
        id="orgao_cobranca",
        titulo="Órgão público cobrando por mensagem",
        explicacao="Detran, Receita, INSS, Correios e tribunais não cobram multas, taxas ou impostos por SMS ou WhatsApp com link ou chave Pix.",
        recomendacao="Consulte no app ou site oficial do órgão (gov.br), nunca pelo link recebido.",
        peso=30,
        padroes=(
            r"\b(detran|receita federal|inss|gov\.?br|governo federal|correios|sefaz|prefeitura|policia federal|banco central|anatel|tribunal|poder judiciario|ministerio)\b",
        ),
        contexto=r"\b(taxa|multa|pagamento|pagar|pague|regulariz\w*|debito|pendencia|pendente|guia|darf|boleto|pix|quitar|cobranca)\b",
        janela=140,
        checa_negacao=False,
        golpes=("cnh-multa", "receita-federal", "falso-inss", "entrega-taxa"),
    ),
    Sinal(
        id="taxa_liberar",
        titulo="Cobra taxa para liberar dinheiro, prêmio ou crédito",
        explicacao="Ninguém precisa pagar para receber: empréstimo, prêmio, indenização ou valor de ação não exigem pagamento antecipado.",
        recomendacao="Não pague. Taxas legítimas são descontadas do valor liberado, nunca cobradas antes.",
        peso=45,
        padroes=(
            r"\b(taxa|custas|tarifa|imposto|seguro|frete|pagamento antecipado|deposito antecipado|valor de liberacao|iof|deposito de garantia|caucao)\b",
        ),
        contexto=r"\b(liberar|libera|liberado|liberacao|desbloquear|desbloqueio|receber|resgatar|resgate|sacar|saque|levantar|alvara|emprestimo|credito|premio|indenizacao|restituicao)\b",
        janela=80,
        checa_negacao=False,
        golpes=("falso-emprestimo", "falso-advogado", "perfil-falso-sorteio", "golpe-tarefas", "golpe-do-amor"),
    ),
    Sinal(
        id="advogado",
        titulo="Fala de advogado, processo ou ação judicial",
        explicacao="Golpistas usam dados reais de processos e se passam pelo seu advogado, geralmente de um número diferente.",
        recomendacao="Ligue para o seu advogado pelo número que você já tinha ou vá ao escritório antes de qualquer pagamento.",
        peso=10,
        padroes=(
            r"\b(advogad[oa]s?|escritorio de advocacia|oab)\b",
            r"\b(acao judicial|acao trabalhista|alvara|precatorio|rpv|causa ganha|ganhou a acao|acao foi ganha|sentenca|processo n|numero do processo)\b",
        ),
        golpes=("falso-advogado",),
    ),
    Sinal(
        id="premio",
        titulo="Promete prêmio, sorteio ou dinheiro a receber",
        explicacao="Prêmios inesperados e ‘valores a receber’ são iscas comuns para cobrar taxas ou roubar dados.",
        recomendacao="Confira no perfil ou site oficial. Prêmio de verdade não cobra taxa.",
        peso=20,
        padroes=(
            r"\bvoce (foi )?(ganhou|sorteado|sorteada|contemplado|contemplada|selecionado|selecionada|premiado|premiada)\b",
            r"\bparabens\b[^.!?\n]{0,50}\b(ganhou|premio|sorteado|selecionado|aprovado|contemplado)\b",
            r"\bpremio\b", r"\bganhador(a)?\b", r"\bvalores? a receber\b", r"\bdinheiro esquecido\b",
            r"\bresgat(e|ar) (seu|o|agora|ate)\b",
        ),
        golpes=("perfil-falso-sorteio", "valores-a-receber"),
    ),
    Sinal(
        id="preco_baixo",
        titulo="Preço ou desconto bom demais",
        explicacao="Preços muito abaixo do valor real, geralmente só no Pix, são a marca das lojas falsas.",
        recomendacao="Compare o preço em lojas conhecidas, pesquise o CNPJ e prefira cartão de crédito virtual.",
        peso=30,
        padroes=(
            r"\b[6-9]\d ?% (de )?(desconto|off)\b",
            r"\b(queima de estoque|liquidacao total|preco de custo|abaixo do preco|quase de graca|preco imperdivel|precos imperdiveis)\b",
            r"\b(precos?|valor(es)?)\b[^.!?\n]{0,20}\b(muito|bem|super) (abaixo|menor|mais barato)\b",
        ),
        checa_negacao=False,
        golpes=("loja-falsa", "falso-leilao", "aluguel-falso"),
    ),
    Sinal(
        id="so_pix",
        titulo="Aceita pagamento só via Pix",
        explicacao="Lojas e vendedores falsos evitam cartão de crédito porque ele permite contestação.",
        recomendacao="Prefira formas de pagamento com proteção ao comprador.",
        peso=15,
        padroes=(r"\b(so|somente|apenas|exclusivamente)\b[^.!?\n]{0,15}\b(pix|deposito|boleto)\b", r"\bpagamento (somente|so|apenas|exclusivamente) (via |no |por )?pix\b"),
        checa_negacao=False,
        golpes=("loja-falsa",),
    ),
    Sinal(
        id="tarefas",
        titulo="Oferece dinheiro por tarefas simples",
        explicacao="Ganhar por curtir vídeos, avaliar produtos ou seguir perfis é o golpe das tarefas: os primeiros pagamentos são isca para depósitos maiores.",
        recomendacao="Emprego de verdade não pede para você pagar para trabalhar. Bloqueie o contato.",
        peso=30,
        padroes=(
            r"\b(curtir|curtindo|curtam|assistir|assistindo|avaliar|avaliando|seguir|comentar)\b[^.!?\n]{0,40}\b(videos?|produtos?|perfis?|posts?|publicacoes|fotos|lojas|canais)\b",
            r"\btarefas? (simples|faceis|rapidas|diarias)\b",
            r"\b(golpe das tarefas|renda extra)\b",
        ),
        golpes=("golpe-tarefas",),
    ),
    Sinal(
        id="ganho_facil",
        titulo="Promete ganho alto e fácil",
        explicacao="Promessas de centenas de reais por dia sem esforço, sem entrevista e sem experiência são isca de golpe.",
        recomendacao="Desconfie de qualquer oferta de dinheiro fácil. Confira a empresa no site oficial.",
        peso=25,
        padroes=(
            r"\b(ganhe|ganhar|ganha|ganho|receba|fature|lucre|tiro|faturo)\b[^.!?\n]{0,30}" + DINHEIRO + r"[^.!?\n]{0,30}\b(por dia|diarios?|por tarefa|por hora|em casa|por semana|por mes|todo dia)\b",
            r"\btrabalh(e|o|ar) (de casa|em casa|pelo celular)\b",
            r"\brecrutador(a)?\b",
            r"\bsem (experiencia|entrevista)\b",
        ),
        golpes=("golpe-tarefas", "falsa-vaga", "deepfake-anuncio"),
    ),
    Sinal(
        id="taxa_vaga",
        titulo="Vaga de emprego que cobra do candidato",
        explicacao="Empresas sérias não cobram curso, uniforme, exame ou cadastro para contratar.",
        recomendacao="Não pague. Confirme a vaga no site ou LinkedIn oficial da empresa.",
        peso=45,
        padroes=(r"\b(aprovad[oa]|vaga|contratad[oa]|contratacao|admissao|processo seletivo|candidat[oa]|selecionad[oa] para)\b",),
        contexto=r"\b(curso|treinamento|uniforme|exame|kit|cadastro|integracao|crachá|cracha)\b[^.!?\n]{0,60}\b(valor|r\$|pix|taxa|pago|pagar|pague|pagamento)\b",
        janela=160,
        critico=True,
        checa_negacao=False,
        golpes=("falsa-vaga",),
    ),
    Sinal(
        id="lucro_garantido",
        titulo="Promete lucro garantido ou sem risco",
        explicacao="Não existe investimento sem risco e com retorno alto. Promessas assim indicam pirâmide ou plataforma falsa.",
        recomendacao="Consulte a empresa na CVM e desconfie de quem você conheceu pela internet oferecendo investimento.",
        peso=30,
        padroes=(
            r"\b(lucros?|retornos?|rendimentos?|ganhos?) garantid[oa]s?\b", r"\bsem (nenhum )?risco\b",
            r"\b(dobr(a|ar|e)|multiplic(a|ar|que)|triplic(a|ar|que))\b[^.!?\n]{0,15}\b(dinheiro|investimento|capital)\b",
        ),
        golpes=("investimento-milagroso",),
    ),
    Sinal(
        id="rendimento_diario",
        titulo="Rendimento diário ou ‘robô’ de investimento",
        explicacao="Rendimentos de vários por cento ao dia ou à semana e ‘robôs’ que operam sozinhos são marcas de esquemas fraudulentos.",
        recomendacao="Compare com investimentos regulados: nenhum rende assim de forma consistente.",
        peso=30,
        padroes=(
            r"\brende(r)? (ate )?\d+([.,]\d+)? ?% (ao|por) (dia|semana|mes)\b", r"\b\d+([.,]\d+)? ?% (ao|por) (dia|semana)\b",
            r"\b(robo (de )?(trader|investimento|ia)|opcoes binarias|sinais de trade|forex)\b",
        ),
        golpes=("investimento-milagroso", "deepfake-anuncio"),
    ),
    Sinal(
        id="pix_errado",
        titulo="Pede devolução de Pix feito ‘por engano’",
        explicacao="No golpe do Pix errado, o golpista pede a devolução (muitas vezes para outra chave) e depois também contesta o Pix original.",
        recomendacao="Confira no extrato se o dinheiro entrou e devolva apenas pelo botão ‘Devolver’ do próprio Pix no app.",
        peso=30,
        padroes=(
            r"\b(pix|transferencia|deposito)\b[^.!?\n]{0,30}\b(errado|por engano|sem querer|equivocad[oa])\b",
            r"\b(fiz|mandei|caiu|enviei|transferi)\b[^.!?\n]{0,30}\b(por engano|errado|sem querer)\b",
            r"\b(devolve|devolva|devolver|estorna|estorne|estornar)\b[^.!?\n]{0,30}\b(pix|valor|dinheiro|transferencia)\b",
        ),
        golpes=("pix-errado",),
    ),
    Sinal(
        id="outra_chave",
        titulo="Pagamento para outra pessoa ou outra chave",
        explicacao="Quando o dinheiro vai para um nome diferente de quem pediu, é muito provável que seja golpe.",
        recomendacao="Leia o nome do recebedor antes de confirmar. Se não for quem pediu, não pague.",
        peso=25,
        padroes=(
            r"\b(outra|nesta|nessa|essa|esta) chave\b",
            r"\b(conta|chave|pix|cpf|nome) (de|da|do|em nome de|no nome d[ao]) (um |uma |minha |meu )?(terceiro|outra pessoa|outro titular|amig[oa]|parceir[oa]|socio|cunhad[oa]|prim[oa]|empresa parceira|mae|pai|irma|irmao|esposa|marido|tia|tio|namorad[oa])\b",
            r"\bem nome de outra pessoa\b",
            r"\b(vai aparecer|aparece|pode aparecer|vai sair) (o )?(nome|outro nome)\b",
        ),
        checa_negacao=False,
        golpes=("numero-novo", "pix-errado", "falso-leilao"),
    ),
    Sinal(
        id="comprovante",
        titulo="Diz que já pagou e manda comprovante",
        explicacao="Comprovantes podem ser editados, e Pix agendado pode ser cancelado. Só vale o dinheiro que aparece no extrato.",
        recomendacao="Confira no extrato do app antes de entregar qualquer produto.",
        peso=20,
        padroes=(
            r"\b(segue|olha|veja|mandei|enviei|ta ai|aqui esta) (o )?comprovante\b",
            r"\bpix agendado\b", r"\bagendei o (pix|pagamento)\b",
            r"\b(demora|pode demorar|cai em) (ate |umas? )?\d* ?(horas?|minutos?|dias?) (pra|para) cair\b",
        ),
        golpes=("comprovante-falso",),
    ),
    Sinal(
        id="pix_demora",
        titulo="Diz que o Pix ‘demora para cair’",
        explicacao="Pix é instantâneo. Quem diz que o dinheiro vai demorar horas costuma ter mandado comprovante falso ou Pix agendado.",
        recomendacao="Não entregue nada antes de ver o valor no extrato.",
        peso=30,
        padroes=(r"\b(demora|pode demorar|leva|cai em)\b[^.!?\n]{0,15}\b(horas?|minutos?|dias?)\b[^.!?\n]{0,10}\b(pra|para) (cair|compensar|entrar)\b",),
        checa_negacao=False,
        golpes=("comprovante-falso",),
    ),
    Sinal(
        id="sinal_reserva",
        titulo="Pede sinal ou entrada para ‘garantir’",
        explicacao="Pedir parte do valor adiantado por Pix para ‘garantir’ um imóvel, carro ou produto é comum em aluguéis e leilões falsos.",
        recomendacao="Só pague depois de confirmar que o bem existe e que o vendedor é quem diz ser — de preferência dentro da plataforma.",
        peso=20,
        padroes=(
            r"\b(para|pra) (garantir|reservar|segurar)\b[^.!?\n]{0,40}\b(pix|sinal|entrada|deposito|\d+ ?%)",
            r"\b(sinal|entrada) de \d+ ?%",
        ),
        checa_negacao=False,
        golpes=("aluguel-falso", "falso-leilao"),
    ),
    Sinal(
        id="boleto_mensagem",
        titulo="Boleto ou segunda via enviada por mensagem",
        explicacao="Boletos enviados por e-mail ou WhatsApp podem ter o código adulterado para pagar o golpista.",
        recomendacao="Emita a segunda via no site ou app oficial e confira o nome do recebedor antes de pagar.",
        peso=12,
        padroes=(r"\b(2a|segunda) via\b", r"\bboleto (atualizado|com desconto|em anexo|anexo)\b"),
        checa_negacao=False,
        golpes=("boleto-qr-adulterado",),
    ),
    Sinal(
        id="ameaca_prisao",
        titulo="Ameaça de prisão ou ação judicial imediata",
        explicacao="Ninguém é preso por mensagem de WhatsApp. Ameaças assim servem para assustar e cobrar.",
        recomendacao="Consulte processos no site do tribunal pelo seu CPF. Não pague nada por link.",
        peso=30,
        padroes=(
            r"\bmandado de prisao\b", r"\b(sera|vai ser|podera ser) (preso|presa|detido|detida|conduzido)\b",
            r"\bnotificacao extrajudicial\b",
        ),
        checa_negacao=False,
        golpes=("falsa-cobranca-judicial", "falso-sequestro"),
    ),
    Sinal(
        id="valor_para_liberar",
        titulo="Pede pagamento para liberar um valor",
        explicacao="Pagar para liberar dinheiro (ação judicial, prêmio, empréstimo, saque) é a assinatura de vários golpes.",
        recomendacao="Não pague. Confirme com a pessoa ou empresa por um canal que você já conhece.",
        peso=35,
        padroes=(
            r"\b(pagar|pague|pagamento|deposit\w*|transferir|transfira|solicit\w* (um |o )?valor|pediu (um |o )?valor|pedindo (um |o )?valor|pede (um |o )?valor|cobr\w*)\b",
        ),
        contexto=r"\b(liberar|liberacao|desbloquear|desbloqueio|resgatar|sacar|saque)\b",
        janela=50,
        checa_negacao=False,
        golpes=("falso-advogado", "falso-emprestimo", "golpe-tarefas"),
    ),
    Sinal(
        id="bug_pix",
        titulo="Fala em ‘bug’ do Pix ou dinheiro que volta em dobro",
        explicacao="Não existe falha no Pix que devolva valores em dobro. A chave divulgada é do golpista.",
        recomendacao="Não envie nada. Denuncie o vídeo ou a mensagem na plataforma.",
        peso=55,
        padroes=(
            r"\b(bug|falha|erro|brecha)\b[^.!?\n]{0,25}\b(do |no )?pix\b",
            r"\b(volta|devolve|retorna|recebe|cai)\b[^.!?\n]{0,25}\b(em )?dobro\b",
            r"\b(dobra|duplica|multiplica) (o |seu )?pix\b",
        ),
        critico=True,
        checa_negacao=False,
        golpes=("bug-do-pix",),
    ),
    Sinal(
        id="suporte_whatsapp",
        titulo="Falso suporte pedindo para mexer na segurança da conta",
        explicacao="O WhatsApp não envia mensagem pedindo para redefinir ou desativar a verificação em duas etapas. O link serve para tomar sua conta.",
        recomendacao="Não clique. Altere configurações de segurança só dentro do próprio aplicativo.",
        peso=55,
        padroes=(
            r"\b(redefin\w*|desativ\w*|recadastr\w*|reconfigur\w*|resetar|alterar)\b[^.!?\n]{0,30}\b(verificacao|confirmacao|autenticacao) (em )?(duas|2) etapas\b",
            r"\b(redefin\w*|recadastr\w*|desativ\w*)\b[^.!?\n]{0,20}\b(seu |o )?pin\b",
        ),
        critico=True,
        checa_negacao=False,
        golpes=("falso-suporte-whatsapp", "whatsapp-clonado"),
    ),
    Sinal(
        id="suporte_falso",
        titulo="Diz ser o suporte do WhatsApp ou da rede social",
        explicacao="Aplicativos de mensagem não entram em contato por conversa para avisar de banimento ou atividade suspeita.",
        recomendacao="Ignore e bloqueie. Verifique a conta pelas configurações do próprio app.",
        peso=20,
        padroes=(
            r"\b(suporte|equipe|central|seguranca) (do |da )?(whats(app)?|instagram|facebook|meta|tiktok)\b",
            r"\b(sua conta|seu (whats(app)?|perfil))\b[^.!?\n]{0,30}\b(banid[oa]|banimento|desativad[oa])\b",
        ),
        checa_negacao=False,
        golpes=("falso-suporte-whatsapp",),
    ),
    Sinal(
        id="dados_pessoais",
        titulo="Pede para ‘confirmar’ dados pessoais",
        explicacao="CPF, nome da mãe, data de nascimento e endereço são usados para abrir contas e pedir empréstimos no seu nome.",
        recomendacao="Se você não iniciou o contato, não confirme nada. Procure a empresa pelo canal oficial.",
        peso=25,
        padroes=(
            r"\bcpf\b", r"\bnome d[ao] (sua )?(mae|pai)\b", r"\bdata de nascimento\b",
            r"\b(seu |o )?endereco completo\b", r"\b(rg|identidade)\b",
        ),
        contexto=r"\b(confirm\w*|inform\w*|envi\w*|mand\w*|pass\w*|digit\w*|atualiz\w*|ped\w*|solicit\w*)\b",
        janela=50,
        golpes=("confirmacao-de-dados", "furto-identidade"),
    ),
    Sinal(
        id="cadastro_pix_telefone",
        titulo="Oferece ‘ajuda’ para cadastrar ou regularizar chave Pix",
        explicacao="Chave Pix se cadastra no app, por você. Banco não liga para ‘ajudar’ nem pede para regularizar o registro.",
        recomendacao="Desligue. Gerencie suas chaves Pix só dentro do app do banco.",
        peso=25,
        padroes=(r"\b(cadastr\w*|regulariz\w*|ativ\w*|valid\w*|registr\w*|atualiz\w*)\b[^.!?\n]{0,30}\b(sua |a )?chave pix\b",),
        checa_negacao=False,
        golpes=("falsa-central",),
    ),
    Sinal(
        id="corrente",
        titulo="Pede para repassar a todos (corrente)",
        explicacao="Correntes e alertas alarmantes espalham boatos, links com vírus e esquemas de pirâmide.",
        recomendacao="Verifique a informação no site oficial antes de repassar. Na dúvida, não repasse.",
        peso=15,
        padroes=(
            r"\b(repasse|repassa|compartilhe|encaminhe|envie|mande|espalhe)\b[^.!?\n]{0,20}\b(para |pra |a )?(todos|\d+|seus|os) (os )?(seus )?(contatos|amigos|grupos)\b",
            r"\b(corrente|nao quebre)\b",
        ),
        checa_negacao=False,
        golpes=("boato-corrente",),
    ),
    Sinal(
        id="ganho_compartilhado",
        titulo="Diz que ganhou dinheiro e chama você para ‘testar’",
        explicacao="‘Ganhei R$ 300, testa aí’ é a isca clássica de contas invadidas: a mensagem é disparada para todos os contatos com um link de golpe.",
        recomendacao="Não clique. Ligue para a pessoa e pergunte se foi ela mesma que mandou — e avise que a conta dela pode ter sido invadida.",
        peso=40,
        padroes=(
            r"\b(ganhei|ganhou|ganhamos|consegui|recebi|caiu|cairam|tirei|fiz|sacou|saquei)\b[^.!?\n]{0,25}" + DINHEIRO,
            r"\b(ganhei|ganhou|consegui|recebi|caiu)\b[^.!?\n]{0,25}\b(dinheiro|grana|pix|premio|bonus|saldo)\b",
        ),
        contexto=r"\b(testa|teste|testar|tenta|tente|tentar|ve se|veja se|faz tambem|faca tambem|consegue tambem|consegue tbm|entra|entre|cadastra|cadastre|baixa|baixe|aproveita|aproveite|corre|link|site|aqui)\b",
        janela=120,
        checa_negacao=False,
        golpes=("link-ganhei-testa-ai", "apostas-plataforma-pagando", "golpe-tarefas"),
    ),
    Sinal(
        id="convite_testar",
        titulo="Convite para ‘testar’ e ver se consegue também",
        explicacao="Mensagens que desafiam você a ‘testar’ se consegue o mesmo ganho servem para levar ao clique no link.",
        recomendacao="Desconfie de qualquer convite para testar um site ou app que paga.",
        peso=15,
        padroes=(
            r"\b(testa|teste|tenta|tente)\b[^.!?\n]{0,15}\b(ai|tambem|tbm|ve se|voce)\b",
            r"\b(ve|veja) se (voce )?consegue\b",
            r"\bconsegue (tambem|tbm)\b",
        ),
        checa_negacao=False,
        golpes=("link-ganhei-testa-ai",),
    ),
    Sinal(
        id="link_mencionado",
        titulo="Fala de um link recebido",
        explicacao="Mesmo sem o endereço colado aqui, links recebidos com promessas ou pedidos são a principal porta de entrada dos golpes.",
        recomendacao="Não abra o link. Se quiser, cole o endereço aqui para analisarmos — sem clicar nele.",
        peso=8,
        padroes=(r"\blinks?\b",),
        checa_negacao=False,
        golpes=("link-ganhei-testa-ai", "phishing-banco"),
    ),
    Sinal(
        id="dinheiro_facil",
        titulo="Promete dinheiro fácil ou rápido",
        explicacao="Promessas de dinheiro fácil aparecem na maioria dos golpes virais.",
        recomendacao="Lembre: se fosse fácil ganhar assim, ninguém precisaria divulgar por mensagem.",
        peso=20,
        padroes=(
            r"\b(dinheiro|grana|renda|ganho|lucro)s? (facil|rapido|rapida|garantid[oa]|extra rapida)\b",
            r"\bsem fazer nada\b", r"\b(ganhar|ganhe|fazer) dinheiro (em casa|pelo celular|rapido|facil|na internet)\b",
            r"\b(saldo|valor|bonus|premio) (liberado|disponivel|creditado)\b",
        ),
        checa_negacao=False,
        golpes=("link-ganhei-testa-ai", "golpe-tarefas", "investimento-milagroso"),
    ),
    Sinal(
        id="apostas",
        titulo="Plataforma de apostas ‘pagando’",
        explicacao="Jogos como ‘tigrinho’ e ‘aviãozinho’ em plataformas ilegais deixam ganhar no início e depois travam o saque ou cobram taxa.",
        recomendacao="Aposta não é renda. Só use casas autorizadas (.bet.br) e nunca pague para sacar.",
        peso=30,
        padroes=(
            r"\b(tigrinho|tigre da sorte|fortune (tiger|ox|rabbit)|aviator|aviaozinho|foguetinho|mines|double|crash)\b",
            r"\bplataforma (nova|pagando|que paga|confiavel)\b", r"\bhorario(s)? pagante(s)?\b", r"\bminutos? pagante(s)?\b",
            r"\b(cassino|casino|slot|roleta|bet|bets|banca)\b[^.!?\n]{0,30}\b(pagando|ganhei|lucro|bonus|deposit\w*|cadastr\w*|link)\b",
        ),
        checa_negacao=False,
        golpes=("apostas-plataforma-pagando",),
    ),
    Sinal(
        id="aluguel_conta",
        titulo="Pede para usar, alugar ou emprestar sua conta",
        explicacao="Ceder sua conta, chave Pix ou CPF para receber e repassar dinheiro alimenta golpes — e é crime para quem empresta.",
        recomendacao="Recuse. Nunca empreste, alugue ou venda sua conta, documentos ou senhas.",
        peso=55,
        padroes=(
            r"\b(alug\w*|empresta\w*|emprest[ae]|vend[ae]r?|ced[ae]r?|usar|uso d[ae])\b[^.!?\n]{0,12}\b(sua |a |tua )?(conta|chave pix|cpf)\b",
            r"\b(receber|receba)\b[^.!?\n]{0,25}\b(transferencias|pagamentos|pix|depositos)\b[^.!?\n]{0,40}\b(repass\w*|transferir|devolver|mandar)\b",
            r"\bconta laranja\b",
        ),
        contexto=r"\b(pago|pagamos|ganhe|ganha|receba|r\$|reais|por semana|por dia|comissao|porcentagem|%|repass\w*|sem risco)\b",
        janela=80,
        critico=True,
        checa_negacao=False,
        golpes=("conta-laranja",),
    ),
    Sinal(
        id="recuperacao",
        titulo="Promete recuperar dinheiro perdido",
        explicacao="Quem procura uma vítima prometendo recuperar o dinheiro mediante taxa está aplicando o ‘golpe dentro do golpe’.",
        recomendacao="Peça a recuperação só pelo seu banco (MED do Pix), Procon, Banco Central ou um advogado que você mesmo escolheu.",
        peso=35,
        padroes=(
            r"\b(recuperamos|recuperar|recuperacao|reaver|devolucao|reembolso|localizamos|rastreamos)\b[^.!?\n]{0,30}\b(seu |o |do )?(dinheiro|valor|valores|prejuizo|saldo|golpe)\b",
            r"\b(vitima|perdeu|caiu)\b[^.!?\n]{0,30}\bgolpe\b",
        ),
        checa_negacao=False,
        golpes=("golpe-recuperacao",),
    ),
    Sinal(
        id="beneficio_social",
        titulo="Fala de benefício do governo liberado ou suspenso",
        explicacao="Bolsa Família, Auxílio Gás, FGTS e PIS não mandam links por SMS nem cobram taxa para liberar valores.",
        recomendacao="Consulte só pelos apps oficiais (Bolsa Família, Caixa Tem, FGTS) ou no CRAS.",
        peso=25,
        padroes=(r"\b(bolsa familia|auxilio( gas| brasil)?|vale gas|fgts|pis|pasep|abono salarial|cadunico|cadastro unico|caixa tem|saque social|beneficio social)\b",),
        contexto=r"\b(liberad\w*|disponivel|saque|sacar|resgat\w*|receber|suspens\w*|bloquead\w*|cancelad\w*|recadastr\w*|atualiz\w*|bonus|extra|parcela|link|clique|acesse|taxa)\b",
        janela=100,
        checa_negacao=False,
        golpes=("falso-beneficio-social",),
    ),
    Sinal(
        id="servico_corte",
        titulo="Ameaça de corte de luz, água ou internet",
        explicacao="Falsas cobranças usam o medo do corte para fazer você pagar na hora, por Pix ou link.",
        recomendacao="Confira débitos no app ou site oficial da companhia e leia o nome do recebedor.",
        peso=20,
        padroes=(
            r"\b(corte|desligamento|suspensao|interrupcao)\b[^.!?\n]{0,25}\b(energia|luz|agua|fornecimento|internet)\b",
            r"\b(corte|desligamento)\b[^.!?\n]{0,20}\b(sera|vai ser|programad\w*|realizad\w*|hoje|amanha|em \d+)\b",
            r"\bdebitos? (na|da|de) (sua )?(conta|fatura) de (luz|energia|agua)\b",
        ),
        checa_negacao=False,
        golpes=("conta-luz-agua",),
    ),
    Sinal(
        id="chantagem",
        titulo="Chantagem: ameaça de expor você",
        explicacao="E-mails e mensagens dizendo que invadiram sua câmera ou têm vídeos seus quase sempre são blefe para cobrar em cripto.",
        recomendacao="Não responda e não pague. Troque a senha citada, se ainda usar, e guarde a mensagem como prova.",
        peso=40,
        padroes=(
            r"\b(invadi|hackeei|tenho acesso)\b[^.!?\n]{0,40}\b(computador|camera|celular|conta|e-?mail|dispositivo)\b",
            r"\b(vou|vamos)\b[^.!?\n]{0,10}\b(enviar|mandar|divulgar|espalhar|publicar|vazar)\b[^.!?\n]{0,40}\b(contatos|familia|amigos|todos|internet)\b",
            r"\b(bitcoin|btc|carteira cripto|criptomoeda|usdt)\b",
        ),
        checa_negacao=False,
        golpes=("chantagem-email",),
    ),
    Sinal(
        id="virus_suporte",
        titulo="Alerta de vírus com pedido de ação",
        explicacao="Avisos de ‘aparelho infectado’ fora do seu antivírus servem para você ligar para um falso suporte ou instalar um programa.",
        recomendacao="Feche a página, não ligue para o número e use só o antivírus que você mesmo instalou.",
        peso=30,
        padroes=(
            r"\b(virus|virus|malware|infectad[oa]|hackead[oa])\b[^.!?\n]{0,40}\b(celular|computador|aparelho|pc|dispositivo|conta)\b",
            r"\b(celular|computador|aparelho|pc|dispositivo)\b[^.!?\n]{0,30}\b(infectad[oa]|com virus|hackead[oa])\b",
            r"\bsuporte tecnico\b",
        ),
        checa_negacao=False,
        golpes=("suporte-tecnico-virus", "mao-fantasma"),
    ),
    Sinal(
        id="chip_portabilidade",
        titulo="Pede código de chip ou portabilidade",
        explicacao="Com o código de portabilidade ou ativação, o golpista leva seu número para outro chip e recebe seus códigos de banco e WhatsApp.",
        recomendacao="Não passe o código. Se ficar sem sinal do nada, ligue para a operadora de outro telefone.",
        peso=35,
        padroes=(r"\b(portabilidade|chip|e-?sim|linha)\b",),
        contexto=r"\b(codigo|cancelad\w*|bloquead\w*|ativa\w*|transferi\w*|manter|troca)\b",
        janela=60,
        checa_negacao=False,
        golpes=("troca-chip",),
    ),
    Sinal(
        id="ingresso",
        titulo="Venda de ingresso fora do site oficial",
        explicacao="Ingressos ‘de sobra’ para eventos esgotados, pagos por Pix, costumam ser falsos ou duplicados.",
        recomendacao="Compre só na bilheteria oficial ou em revenda com garantia.",
        peso=20,
        padroes=(r"\bingressos?\b",),
        contexto=r"\b(pix|vend\w*|faco|esgotad\w*|sobr\w*|barato|transfir\w*|agora)\b",
        janela=80,
        checa_negacao=False,
        golpes=("ingresso-falso",),
    ),
    Sinal(
        id="milhas_passagens",
        titulo="Passagens ou milhas baratas por Pix",
        explicacao="Agências e vendedores de milhas falsos cobram por Pix e somem antes da viagem.",
        recomendacao="Confira o localizador no site da companhia aérea e prefira agências cadastradas no Cadastur.",
        peso=20,
        padroes=(r"\b(passage(m|ns)|pacote de viagem|milhas)\b",),
        contexto=r"\b(pix|barat\w*|promocao|ultimas vagas|por r\$|so hoje|desconto)\b",
        janela=80,
        checa_negacao=False,
        golpes=("passagens-milhas",),
    ),
    Sinal(
        id="presente_taxa",
        titulo="Presente ou entrega que cobra do destinatário",
        explicacao="Presente de verdade não cobra taxa de quem recebe. A ‘taxa na maquininha’ costuma registrar valor alto ou copiar o cartão.",
        recomendacao="Recuse pagar e confirme com quem teria mandado.",
        peso=30,
        padroes=(r"\b(presente|cesta|flores|buque|brinde|encomenda surpresa)\b",),
        contexto=r"\b(taxa|maquininha|no cartao|pagar|pague|frete|r\$)\b",
        janela=80,
        checa_negacao=False,
        golpes=("entrega-presente", "perfil-falso-sorteio", "pesquisa-brinde"),
    ),
    Sinal(
        id="divida_desconto",
        titulo="Desconto enorme para quitar dívida",
        explicacao="Ofertas de ‘limpe seu nome’ com descontos absurdos, por mensagem, desviam o pagamento para golpistas.",
        recomendacao="Negocie só pelos canais oficiais do credor e confira o recebedor do boleto.",
        peso=25,
        padroes=(
            r"\blimp(e|ar|a) (o |seu )?nome\b", r"\b(quitar|quite|quitacao|renegoci\w*)\b[^.!?\n]{0,30}\bdividas?\b",
            r"\bfeirao\b[^.!?\n]{0,30}\b(divida|limpa|acordo|serasa)\b",
        ),
        checa_negacao=False,
        golpes=("limpa-nome",),
    ),
    Sinal(
        id="pesquisa_brinde",
        titulo="Pesquisa ou aniversário de marca com prêmio",
        explicacao="Falsas pesquisas de marcas famosas prometem kits e dinheiro e terminam cobrando frete, dados ou compartilhamento.",
        recomendacao="Confira a promoção no site oficial da marca e não pague frete de brinde.",
        peso=25,
        padroes=(
            r"\b(responda|responder|participe|participar)\b[^.!?\n]{0,15}\bpesquisa\b",
            r"\b(aniversario|\d+ anos)\b[^.!?\n]{0,30}\b(ganhe|ganha|kit|premio|brinde|distribuindo|sorteando)\b",
        ),
        checa_negacao=False,
        golpes=("pesquisa-brinde",),
    ),
    Sinal(
        id="votacao",
        titulo="Pede voto em concurso",
        explicacao="Falsas votações (‘vota na minha sobrinha’) servem para tomar seu WhatsApp com o código ou com um QR Code.",
        recomendacao="Não vote por links recebidos. Votação não precisa do seu código nem de QR Code.",
        peso=30,
        padroes=(r"\b(vota|vote|votar|votacao|votem)\b",),
        contexto=r"\b(concurso|link|codigo|sobrinh\w*|filh\w*|net[oa]|amig\w*|ajuda|rapidinho|confirm\w*)\b",
        janela=80,
        checa_negacao=False,
        golpes=("vote-no-amigo",),
    ),
    Sinal(
        id="app_versao_especial",
        titulo="Versão ‘especial’ de aplicativo",
        explicacao="Não existe WhatsApp Gold, Premium ou Plus oficial. Esses arquivos são vírus.",
        recomendacao="Atualize aplicativos só pela loja oficial.",
        peso=35,
        padroes=(r"\b(whats(app)?|zap|instagram|tiktok|netflix)\b[^.!?\n]{0,10}\b(gold|premium|plus|pro|vip|gratis)\b",),
        checa_negacao=False,
        golpes=("whatsapp-premium",),
    ),
    Sinal(
        id="selfie",
        titulo="Pede selfie, vídeo do rosto ou foto de documento",
        explicacao="Selfies e vídeos do rosto podem ser usados para abrir contas e contratar empréstimos no seu nome.",
        recomendacao="Só faça validação facial dentro do app oficial, por iniciativa sua — nunca a pedido de alguém por mensagem.",
        peso=35,
        padroes=(
            r"\bselfie\b", r"\b(video|foto) (do|de) (seu |sua )?(rosto|face)\b", r"\breconhecimento facial\b",
            r"\bbiometria facial\b", r"\bfoto (segurando|com) (o |seu |sua )?(documento|rg|cnh)\b",
            r"\b(foto|imagem|copia) (do|de|da) (seu |sua )?(rg|cnh|documento|identidade)\b",
        ),
        contexto=ACAO_PEDIR + r"|\b(tire|tira|grave|grava|faca|faz|envie|manda)\b",
        janela=60,
        golpes=("falso-inss", "falso-advogado", "falsa-vaga"),
    ),
    Sinal(
        id="emergencia",
        titulo="Relata emergência, acidente ou sequestro",
        explicacao="Histórias de acidente, prisão, hospital ou sequestro são usadas para gerar desespero e pedir dinheiro imediato.",
        recomendacao="Desligue e ligue para o familiar ou alguém que esteja com ele. Em caso de ameaça, ligue 190.",
        peso=20,
        padroes=(
            r"\b(sequestrad[oa]|sequestro|sequestramos|estamos com (seu|sua))\b",
            r"\b(sofreu|sofri|teve|tive|bati|bateu)\b[^.!?\n]{0,10}\b(acidente|o carro|a moto)\b",
            r"\b(esta|estou|ficou|fiquei|foi|fui) pres[oa]\b(?! (na|no|pela|pelo) (alfandega|receita|correios?))", r"\b(hospital|internad[oa]|cirurgia urgente)\b",
            r"\bguincho\b", r"\bfianca\b",
        ),
        golpes=("falso-sequestro", "voz-clonada", "numero-novo"),
    ),
    Sinal(
        id="sigilo",
        titulo="Pede segredo ou para não desligar",
        explicacao="‘Não conte a ninguém’ e ‘não desligue’ servem para isolar você e impedir que alguém de confiança perceba o golpe.",
        recomendacao="Desligue e converse com alguém de confiança ou com o banco pelo canal oficial.",
        peso=20,
        padroes=(
            r"\bnao (conte|fale|comente|avise|diga|conta|fala)\b[^.!?\n]{0,30}\b(ninguem|gerente|familia|banco|agencia|policia)\b",
            r"\b(segredo|sigilo|sigiloso|confidencial)\b",
            r"\bnao (desligue|desliga)\b", r"\bfique na linha\b",
        ),
        checa_negacao=False,
        golpes=("falsa-central", "falso-sequestro", "golpe-do-amor"),
    ),
    Sinal(
        id="falsa_central",
        titulo="Diz ser da central de segurança ou do gerente",
        explicacao="Golpistas se apresentam como ‘central de segurança’, ‘setor antifraude’ ou ‘seu gerente’ para ganhar confiança.",
        recomendacao="Desligue e ligue você mesmo para o banco pelo número do verso do cartão ou pelo app.",
        peso=15,
        padroes=(
            r"\b(central|setor|departamento|equipe|nucleo|area) (de |do |da )?(seguranca|antifraude|anti-fraude|fraudes?|prevencao|monitoramento|cadastro|relacionamento|atualizacao cadastral)\b",
            r"\bgerente (da sua conta|do banco|da agencia|do seu banco)\b",
            r"\b(falo|falamos|ligo|ligamos|sou) d[oa] (seu )?(banco|central|agencia)\b",
        ),
        checa_negacao=False,
        golpes=("falsa-central", "mao-fantasma"),
    ),
    Sinal(
        id="compra_suspeita",
        titulo="Alerta de compra ou transação ‘suspeita’",
        explicacao="Alertas falsos de compras altas assustam para que você ligue para o número ou clique no link dos golpistas.",
        recomendacao="Abra o app do banco e veja se a compra existe. Não use telefones ou links da mensagem.",
        peso=15,
        padroes=(
            r"\bcompras?\b[^.!?\n]{0,60}\b(nao reconhecida|suspeita|nao autorizada|aprovada|realizada|no valor|de r\$)",
            r"\btransac(ao|oes)\b[^.!?\n]{0,40}\b(suspeita|nao reconhecida|nao autorizada)",
            r"\b(nao reconhece|nao reconheceu|voce reconhece)\b",
        ),
        checa_negacao=False,
        golpes=("compra-nao-reconhecida",),
    ),
    Sinal(
        id="resolver_por_contato",
        titulo="Manda você ligar ou responder para resolver",
        explicacao="Quando a própria mensagem traz o canal para ‘resolver’, esse canal pode ser dos golpistas.",
        recomendacao="Use apenas canais que você já conhece: app oficial, site digitado por você ou número do verso do cartão.",
        peso=10,
        padroes=(r"\b(ligue|ligar|entre em contato|responda|retorne|chame|clique|acesse)\b",),
        contexto=r"\b(cancelar|cancelamento|estornar|estorno|bloquear|desbloquear|regularizar|evitar|resolver|contestar)\b",
        janela=80,
        golpes=("compra-nao-reconhecida", "falsa-central"),
    ),
    Sinal(
        id="telefone",
        titulo="Traz um telefone para contato",
        explicacao="Golpistas colocam o próprio número na mensagem. Prefira sempre o número que você já conhece.",
        recomendacao="Compare com o número oficial no verso do cartão ou no site da empresa.",
        peso=5,
        padroes=(r"\b0 ?800[\s.-]?\d{3}[\s.-]?\d{4}\b", r"\(?\b\d{2}\)?[\s.-]?9?\d{4}[\s.-]?\d{4}\b"),
        checa_negacao=False,
    ),
    Sinal(
        id="pede_clique",
        titulo="Pede para clicar em link",
        explicacao="Links em mensagens inesperadas podem levar a sites falsos ou instalar vírus.",
        recomendacao="Não clique. Digite você mesmo o endereço oficial no navegador.",
        peso=10,
        padroes=(
            r"\b(clique|clica|clicar)\b", r"\b(acesse|acessar|acessa|entre) (no|neste|nesse|pelo|o|aqui|abaixo|agora)\b(?! (seu )?(app|aplicativo|site oficial))",
            r"\blink (abaixo|acima|a seguir)\b", r"\b(pelo|no|neste|nesse|este|esse) link\b",
        ),
    ),
    Sinal(
        id="entrega",
        titulo="Encomenda retida ou taxa de entrega",
        explicacao="Mensagens de ‘encomenda retida’ com link de pagamento imitam Correios e transportadoras.",
        recomendacao="Rastreie digitando o código no site ou app oficial da transportadora.",
        peso=30,
        padroes=(
            r"\b(encomenda|pacote|objeto|remessa|pedido|mercadoria)\b[^.!?\n]{0,40}\b(retid[oa]|aguardando pagamento|taxad[oa]|tributad[oa]|parad[oa]|bloquead[oa]|nao (pode ser )?entregue|devolvid[oa]|presa|preso)\b",
            r"\b(taxa|tarifa) (de )?(entrega|reentrega|alfandega|alfandegaria|importacao|desembaraco)\b",
        ),
        golpes=("entrega-taxa", "golpe-do-amor"),
    ),
    Sinal(
        id="emprestimo",
        titulo="Oferece empréstimo ou crédito fácil",
        explicacao="Ofertas de crédito pré-aprovado, até para negativados, são usadas para cobrar taxas antecipadas.",
        recomendacao="Só contrate crédito em instituições autorizadas pelo Banco Central e nunca pague antes de receber.",
        peso=10,
        padroes=(
            r"\bemprestimo\b", r"\bcredito (pre-?aprovado|aprovado|liberado|disponivel)\b",
            r"\b(mesmo )?(negativado|com restricao|nome sujo)\b", r"\bsem consulta (ao )?(spc|serasa)\b",
        ),
        checa_negacao=False,
        golpes=("falso-emprestimo",),
    ),
    Sinal(
        id="romance",
        titulo="Linguagem de romance com estranho",
        explicacao="No golpe do amor, o criminoso cria um relacionamento virtual e depois pede dinheiro.",
        recomendacao="Não envie dinheiro a quem você nunca encontrou pessoalmente. Faça busca reversa das fotos.",
        peso=15,
        padroes=(
            r"\b(meu amor|minha querida|meu querido|minha linda|minha princesa)\b",
            r"\b(militar|medico|engenheiro|piloto|soldado)\b[^.!?\n]{0,20}\b(americano|estrangeiro|em missao|da onu|em plataforma|no exterior)\b",
            r"\b(presente|caixa|pacote) (que )?(eu )?(te )?(enviei|mandei)\b", r"\bheranca\b",
        ),
        checa_negacao=False,
        golpes=("golpe-do-amor",),
    ),
    Sinal(
        id="leilao",
        titulo="Leilão com pagamento por Pix",
        explicacao="Sites falsos de leilão anunciam bens muito baratos e pedem pagamento para contas de terceiros.",
        recomendacao="Confira o leiloeiro na Junta Comercial do estado e veja o bem pessoalmente.",
        peso=20,
        padroes=(r"\bleil(ao|oes)\b", r"\bleiloeir[oa]\b", r"\barremat\w*\b", r"\blance (foi o )?vencedor\b"),
        contexto=r"\b(pix|deposito|transferencia|entrada|sinal|pagamento)\b",
        janela=160,
        checa_negacao=False,
        golpes=("falso-leilao",),
    ),
)

SINAIS_POR_ID = {s.id: s for s in SINAIS}

# Sinais "tranquilizadores": reduzem um pouco a pontuação (nunca anulam um sinal crítico).
POSITIVOS: tuple[tuple[str, str], ...] = (
    (r"\b(pelo|no|o|em seu|no seu|seu) (app|aplicativo) oficial\b", "Indica o aplicativo oficial como canal"),
    (r"\bnumero (que esta |do |no )?(no )?verso do (seu )?cartao\b", "Orienta a ligar para o número do verso do cartão"),
    (r"\bnunca (pedimos|solicitamos|pede|pedira|vamos pedir|enviamos)\b", "Avisa que nunca pede dados ou senhas"),
    (r"\bnao (clique|responda|compartilhe|informe)\b", "Orienta a não clicar ou não compartilhar dados"),
)

# ---------------------------------------------------------------------------
# Combinações de sinais (o todo é mais perigoso que as partes)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Combo:
    id: str
    titulo: str
    explicacao: str
    requer: tuple[tuple[str, ...], ...]  # cada grupo: basta um dos sinais
    bonus: int
    critico: bool = False
    golpes: tuple[str, ...] = ()


COMBOS: tuple[Combo, ...] = (
    Combo("novo_numero_dinheiro", "Número novo pedindo dinheiro",
          "É exatamente o roteiro do golpe do falso parente/amigo no WhatsApp.",
          (("numero_novo",), ("pede_dinheiro", "outra_chave")), 35, True, ("numero-novo",)),
    Combo("advogado_pagamento", "Advogado pedindo pagamento para liberar valor",
          "Advogado não pede Pix por mensagem para liberar valor de ação. É o golpe do falso advogado.",
          (("advogado",), ("taxa_liberar", "pede_dinheiro", "valor_para_liberar")), 35, True, ("falso-advogado",)),
    Combo("compra_canal_proprio", "Alerta de compra com canal próprio para cancelar",
          "Alertas falsos de compra trazem o telefone ou link dos golpistas para você ‘cancelar’.",
          (("compra_suspeita",), ("resolver_por_contato", "telefone", "link")), 25, False, ("compra-nao-reconhecida",)),
    Combo("urgencia_dinheiro", "Pressa + pedido de dinheiro",
          "Pedir dinheiro com urgência é a combinação mais comum dos golpes.",
          (("urgencia",), ("pede_dinheiro", "taxa_liberar", "orgao_cobranca")), 15),
    Combo("ameaca_link", "Ameaça + link ou cobrança",
          "Ameaçar e oferecer a ‘solução’ por link ou pagamento é típico de mensagens falsas de órgãos e bancos.",
          (("ameaca",), ("link", "pede_clique", "orgao_cobranca", "pede_dinheiro")), 15),
    Combo("emergencia_dinheiro", "Emergência + pedido de dinheiro",
          "Histórias de emergência seguidas de pedido de Pix são o roteiro do falso sequestro e da voz clonada.",
          (("emergencia",), ("pede_dinheiro", "outra_chave")), 25, False, ("falso-sequestro", "voz-clonada")),
    Combo("orgao_link", "Órgão público cobrando por link",
          "Órgãos públicos não mandam link de pagamento por SMS ou WhatsApp.",
          (("orgao_cobranca",), ("link", "pede_clique", "link_falso")), 25, True, ("cnh-multa", "receita-federal", "falso-inss")),
    Combo("pagar_para_trabalhar", "Pagar para trabalhar ou sacar",
          "Oferta de renda que pede depósito ou taxa é o golpe das tarefas.",
          (("tarefas", "ganho_facil"), ("taxa_liberar", "pede_dinheiro", "valor_para_liberar")), 25, True, ("golpe-tarefas",)),
    Combo("premio_taxa", "Prêmio que exige pagamento ou clique",
          "Prêmio de verdade não cobra taxa nem pede dados por link.",
          (("premio",), ("taxa_liberar", "pede_dinheiro", "link", "pede_clique", "codigo_verificacao")), 20, False, ("perfil-falso-sorteio", "valores-a-receber")),
    Combo("entrega_link", "Encomenda retida + link ou pagamento",
          "Cobrança de taxa de entrega por link é golpe recorrente em nome de Correios e transportadoras.",
          (("entrega",), ("link", "pede_clique", "pede_dinheiro", "taxa_liberar")), 20, False, ("entrega-taxa",)),
    Combo("central_transacao", "Falsa central pedindo ação financeira",
          "Quem diz ser da central de segurança e pede transferência ou dados está aplicando o golpe da falsa central.",
          (("falsa_central",), ("pede_dinheiro", "outra_chave", "acesso_remoto", "credenciais", "dados_cartao")), 20, False, ("falsa-central",)),
    Combo("pix_errado_outra_chave", "Devolução de Pix para outra chave",
          "Devolver Pix para uma chave diferente de quem enviou é a armadilha do golpe do Pix errado.",
          (("pix_errado",), ("outra_chave",)), 25, True, ("pix-errado",)),
    Combo("investimento_pagamento", "Investimento milagroso com depósito",
          "Lucro garantido e pedido de depósito: características de pirâmide ou plataforma falsa.",
          (("lucro_garantido", "rendimento_diario"), ("pede_dinheiro", "taxa_liberar", "link", "pede_clique")), 20, False, ("investimento-milagroso",)),
    Combo("emprestimo_taxa", "Empréstimo com taxa antecipada",
          "Empréstimo de verdade não cobra para liberar o dinheiro.",
          (("emprestimo",), ("taxa_liberar", "valor_para_liberar")), 20, True, ("falso-emprestimo",)),
    Combo("romance_dinheiro", "Romance virtual + dinheiro",
          "Relacionamento com estranho que termina em pedido de dinheiro ou taxa é o golpe do amor.",
          (("romance",), ("pede_dinheiro", "taxa_liberar", "entrega")), 25, True, ("golpe-do-amor",)),
    Combo("tarefas_ganho", "Tarefas simples com ganho alto",
          "Dinheiro alto por curtir ou avaliar conteúdo é o roteiro do golpe das tarefas.",
          (("tarefas",), ("ganho_facil",)), 15, False, ("golpe-tarefas",)),
    Combo("piramide", "Lucro garantido com rendimento diário",
          "Garantia de lucro somada a rendimento diário alto é característica de pirâmide financeira.",
          (("lucro_garantido",), ("rendimento_diario",)), 20, True, ("investimento-milagroso",)),
    Combo("comprovante_pressa", "Comprovante + Pix que ‘demora’",
          "Dizer que já pagou e que o Pix demora para cair é a tática do comprovante falso ou do Pix agendado.",
          (("comprovante",), ("pix_demora",)), 15, False, ("comprovante-falso",)),
    Combo("dados_contato_ativo", "Pedido de dados + contato que você não pediu",
          "Quem se apresenta como empresa e pede para ‘confirmar’ seus dados está montando um furto de identidade.",
          (("dados_pessoais",), ("falsa_central", "ameaca", "link", "pede_clique", "credenciais", "urgencia")), 15, False, ("confirmacao-de-dados",)),
    Combo("pix_ajuda_central", "Central oferecendo ‘ajuda’ com chave Pix",
          "Falsa central que oferece cadastrar chave Pix ou pede ‘teste’ é golpe conhecido.",
          (("cadastro_pix_telefone",), ("falsa_central", "conta_segura", "pede_dinheiro")), 25, True, ("falsa-central",)),
    Combo("suporte_link", "Falso suporte + link",
          "Mensagem de ‘suporte’ com link para resolver a conta é a forma de tomar seu WhatsApp ou perfil.",
          (("suporte_falso",), ("link", "pede_clique", "codigo_verificacao", "ameaca")), 25, True, ("falso-suporte-whatsapp",)),
    Combo("corrente_link", "Corrente com link ou cadastro",
          "Corrente que manda clicar ou cadastrar o CPF costuma ser golpe para roubar dados.",
          (("corrente",), ("link", "pede_clique", "dados_pessoais", "orgao_cobranca")), 20, False, ("boato-corrente",)),
    Combo("isca_ganho_link", "Ganho de dinheiro + link para testar",
          "‘Ganhei, testa aí’ acompanhado de link é o roteiro de contas invadidas espalhando golpe para os contatos.",
          (("ganho_compartilhado", "dinheiro_facil", "apostas"), ("link", "pede_clique", "convite_testar")), 25, False, ("link-ganhei-testa-ai",)),
    Combo("apostas_dinheiro", "Plataforma de aposta + ganho ou depósito",
          "Plataforma ‘pagando’ com promessa de ganho ou pedido de depósito é como funcionam as bets ilegais e manipuladas.",
          (("apostas",), ("ganho_compartilhado", "dinheiro_facil", "pede_dinheiro", "taxa_liberar", "valor_para_liberar", "link")), 25, True, ("apostas-plataforma-pagando",)),
    Combo("recuperacao_taxa", "Recuperação de dinheiro mediante pagamento",
          "Cobrar para devolver dinheiro perdido em golpe é o ‘golpe dentro do golpe’.",
          (("recuperacao",), ("taxa_liberar", "valor_para_liberar", "pede_dinheiro")), 30, True, ("golpe-recuperacao",)),
    Combo("beneficio_link", "Benefício social por link ou com taxa",
          "Programas do governo não mandam link por SMS nem cobram para liberar benefício.",
          (("beneficio_social",), ("link", "pede_clique", "taxa_liberar", "valor_para_liberar", "urgencia", "ameaca")), 25, True, ("falso-beneficio-social",)),
    Combo("corte_pagamento", "Ameaça de corte + pagamento imediato",
          "Exigir pagamento na hora para evitar corte de serviço é tática de cobrança falsa.",
          (("servico_corte",), ("pede_dinheiro", "urgencia", "link", "pede_clique", "so_pix", "preco_baixo")), 20, False, ("conta-luz-agua",)),
    Combo("chantagem_pagamento", "Ameaça de exposição + pagamento",
          "Ameaçar expor alguém e cobrar, principalmente em cripto, é extorsão.",
          (("chantagem",), ("pede_dinheiro", "urgencia", "chantagem")), 20, True, ("chantagem-email",)),
    Combo("virus_contato", "Alerta de vírus + telefone ou instalação",
          "Falsos alertas de vírus mandam ligar para um ‘suporte’ ou instalar um programa.",
          (("virus_suporte",), ("telefone", "resolver_por_contato", "acesso_remoto", "link", "pede_clique")), 25, True, ("suporte-tecnico-virus",)),
    Combo("chip_codigo", "Operadora pedindo código",
          "Pedir código para ‘manter sua linha’ é como os golpistas trocam seu chip.",
          (("chip_portabilidade",), ("codigo_verificacao", "credenciais", "ameaca", "urgencia")), 25, True, ("troca-chip",)),
    Combo("ingresso_pix", "Ingresso por Pix com pressa",
          "Venda de ingresso por Pix, com pressa, fora da plataforma oficial é o padrão do ingresso falso.",
          (("ingresso",), ("urgencia", "pede_dinheiro", "so_pix", "preco_baixo")), 20, False, ("ingresso-falso",)),
    Combo("viagem_pix", "Viagem barata só no Pix",
          "Passagem ou pacote muito barato pago por Pix a desconhecido costuma ser golpe.",
          (("milhas_passagens",), ("so_pix", "urgencia", "preco_baixo", "pede_dinheiro")), 20, False, ("passagens-milhas",)),
    Combo("divida_pix", "Quitação de dívida por Pix ou link",
          "Renegociação de verdade acontece no canal oficial do credor.",
          (("divida_desconto",), ("pede_dinheiro", "urgencia", "link", "pede_clique", "so_pix")), 20, False, ("limpa-nome",)),
    Combo("votacao_codigo", "Votação que pede código ou link",
          "Votar não exige o código do seu WhatsApp.",
          (("votacao",), ("codigo_verificacao", "link", "pede_clique")), 30, True, ("vote-no-amigo",)),
    Combo("pesquisa_pagamento", "Pesquisa premiada com frete, dados ou repasse",
          "Brinde que cobra frete, pede dados ou exige compartilhamento é golpe.",
          (("pesquisa_brinde", "presente_taxa"), ("taxa_liberar", "pede_dinheiro", "corrente", "link", "pede_clique", "premio")), 20, False, ("pesquisa-brinde",)),
    Combo("app_especial_link", "Versão especial de app por link",
          "Aplicativo ‘especial’ baixado por link é vírus.",
          (("app_versao_especial",), ("link", "pede_clique", "acesso_remoto")), 25, True, ("whatsapp-premium",)),
    Combo("loja_so_pix", "Desconto absurdo + só Pix",
          "Preço muito abaixo do mercado e pagamento só por Pix: perfil clássico de loja falsa.",
          (("preco_baixo",), ("so_pix", "urgencia", "link")), 20, False, ("loja-falsa",)),
)

# ---------------------------------------------------------------------------
# Análise de links
# ---------------------------------------------------------------------------

DOMINIOS_OFICIAIS = (
    "gov.br", "jus.br", "leg.br", "mp.br", "bcb.gov.br", "caixa.gov.br",
    "bb.com.br", "itau.com.br", "bradesco.com.br", "santander.com.br", "nubank.com.br",
    "inter.co", "bancointer.com.br", "c6bank.com.br", "sicredi.com.br", "sicoob.com.br",
    "banrisul.com.br", "btgpactual.com", "picpay.com", "mercadopago.com.br", "pagbank.com.br",
    "correios.com.br", "mercadolivre.com.br", "magazineluiza.com.br", "magalu.com",
    "amazon.com.br", "shopee.com.br", "americanas.com.br", "olx.com.br", "whatsapp.com",
    "serasa.com.br", "febraban.org.br", "oab.org.br", "receita.fazenda.gov.br",
)

MARCAS = (
    "itau", "bradesco", "santander", "nubank", "caixa", "bancodobrasil", "bb", "inter",
    "sicredi", "sicoob", "picpay", "mercadopago", "pagbank", "pagseguro", "c6", "correios",
    "detran", "gov", "govbr", "receita", "inss", "serasa", "mercadolivre", "magalu", "amazon",
    "shopee", "americanas", "olx", "whatsapp", "pix", "bcb", "cnh", "renavam", "febraban",
)

ENCURTADORES = (
    "bit.ly", "tinyurl.com", "cutt.ly", "is.gd", "rb.gy", "t.ly", "shorturl.at", "encurtador.com.br",
    "goo.gl", "ow.ly", "tiny.cc", "s.id", "rebrand.ly", "bitly.com", "v.gd", "abre.ai", "l1nk.dev",
)

TLDS_SUSPEITOS = (
    "xyz", "top", "click", "online", "site", "shop", "info", "live", "icu", "buzz", "link", "vip",
    "club", "store", "website", "cc", "monster", "rest", "cyou", "sbs", "cfd", "lat", "beauty", "fun",
)

_URL_RE = re.compile(
    r"(?<![@\w.])((?:https?://|www\.)[^\s<>\"']+"
    r"|(?:[a-z0-9-]+\.)+(?:com|net|org|br|xyz|top|click|online|site|shop|info|live|icu|buzz|link|app|io|co|me|vip|club|store|website|cc|ru|cn|ly|gl|at|gd|id|ai|dev|monster|rest|cyou|sbs|cfd|lat|beauty|fun)\b(?:/[^\s<>\"']*)?)"
)

SINAIS_LINK = {
    "link": Sinal("link", "Contém link", "Links em mensagens inesperadas podem levar a páginas falsas.",
                  "Não clique. Digite o endereço oficial no navegador.", 8),
    "link_encurtado": Sinal("link_encurtado", "Link encurtado", "Links encurtados escondem o endereço real de destino.",
                            "Não clique em links encurtados recebidos em mensagens inesperadas.", 20,
                            golpes=("phishing-banco", "entrega-taxa")),
    "link_tld": Sinal("link_tld", "Endereço com terminação incomum", "Terminações como .xyz, .top, .online e .site são baratas e muito usadas em sites falsos.",
                      "Empresas e órgãos brasileiros costumam usar .com.br ou .gov.br.", 15,
                      golpes=("phishing-banco", "cnh-multa", "loja-falsa")),
    "link_falso": Sinal("link_falso", "Endereço imita marca ou órgão oficial", "O link usa o nome de um banco, loja ou órgão, mas não é o endereço oficial.",
                        "Não clique. Compare com o endereço oficial digitando-o você mesmo.", 35, critico=False,
                        golpes=("phishing-banco", "cnh-multa", "receita-federal", "entrega-taxa")),
    "link_ip": Sinal("link_ip", "Link com número de IP", "Sites legítimos quase nunca usam números no lugar do nome.",
                     "Não clique.", 25, golpes=("phishing-banco",)),
    "link_inseguro": Sinal("link_inseguro", "Link sem cadeado (http)", "Endereços sem https não protegem os dados digitados.",
                           "Nunca digite senha ou dados em sites sem https.", 8),
}


def _host(url: str) -> str:
    host = re.sub(r"^(https?://)", "", url)
    host = host.split("/")[0].split("?")[0].split("#")[0].split(":")[0]
    host = host.strip(".,;)!")
    return host[4:] if host.startswith("www.") else host


def _eh_oficial(host: str) -> bool:
    return any(host == d or host.endswith("." + d) for d in DOMINIOS_OFICIAIS)


def analisar_link(url: str) -> dict[str, Any]:
    host = _host(url)
    partes = re.split(r"[.-]", host)
    tld = host.rsplit(".", 1)[-1] if "." in host else ""
    problemas: list[str] = []
    oficial = _eh_oficial(host)
    if not oficial:
        if host in ENCURTADORES:
            problemas.append("link_encurtado")
        if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host):
            problemas.append("link_ip")
        if tld in TLDS_SUSPEITOS:
            problemas.append("link_tld")
        if any(m in partes for m in MARCAS) or any(m in host.replace("-", "") for m in MARCAS if len(m) >= 5):
            problemas.append("link_falso")
        if url.startswith("http://"):
            problemas.append("link_inseguro")
    return {"url": url, "host": host, "oficial": oficial, "problemas": problemas}


# ---------------------------------------------------------------------------
# Resultado
# ---------------------------------------------------------------------------

VEREDITOS = {
    "golpe": {
        "rotulo": "É GOLPE",
        "emoji": "🚨",
        "descricao": "Esta mensagem tem sinais clássicos de golpe. Não responda, não clique, não passe dados e não pague nada.",
    },
    "suspeito": {
        "rotulo": "MUITO SUSPEITO",
        "emoji": "⚠️",
        "descricao": "Há vários sinais de alerta. Não faça nada antes de confirmar por um canal oficial que você mesmo procurou.",
    },
    "atencao": {
        "rotulo": "ATENÇÃO",
        "emoji": "🔎",
        "descricao": "Encontramos alguns pontos que merecem cuidado. Confirme a história antes de agir.",
    },
    "sem_sinais": {
        "rotulo": "NENHUM SINAL CONHECIDO",
        "emoji": "✅",
        "descricao": "Não encontramos padrões de golpe conhecidos. Isso não garante que seja real: se envolver dinheiro ou dados, confirme pelo canal oficial.",
    },
}


@dataclass
class Achado:
    sinal: Sinal
    trechos: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class Resultado:
    texto: str
    veredito: str
    pontuacao: int
    achados: list[Achado]
    combos: list[Combo]
    positivos: list[str]
    links: list[dict[str, Any]]
    golpes_relacionados: list[dict[str, Any]]
    recomendacoes: list[str]

    @property
    def info(self) -> dict[str, str]:
        return VEREDITOS[self.veredito]

    @property
    def critico(self) -> bool:
        return any(a.sinal.critico for a in self.achados) or any(c.critico for c in self.combos)

    def segmentos(self) -> list[dict[str, Any]]:
        """Divide o texto original em partes normais e destacadas (para exibição)."""
        marcas: list[tuple[int, int, str]] = []
        for achado in self.achados:
            for ini, fim in achado.trechos:
                marcas.append((ini, fim, achado.sinal.titulo))
        marcas.sort()
        unidas: list[list[Any]] = []
        for ini, fim, titulo in marcas:
            if unidas and ini <= unidas[-1][1]:
                unidas[-1][1] = max(unidas[-1][1], fim)
                if titulo not in unidas[-1][2]:
                    unidas[-1][2].append(titulo)
            else:
                unidas.append([ini, fim, [titulo]])
        partes, pos = [], 0
        for ini, fim, titulos in unidas:
            if ini > pos:
                partes.append({"texto": self.texto[pos:ini], "marcado": False})
            partes.append({"texto": self.texto[ini:fim], "marcado": True, "dica": " · ".join(titulos)})
            pos = fim
        if pos < len(self.texto):
            partes.append({"texto": self.texto[pos:], "marcado": False})
        return partes

    def para_dict(self) -> dict[str, Any]:
        return {
            "veredito": self.veredito,
            "rotulo": self.info["rotulo"],
            "descricao": self.info["descricao"],
            "pontuacao": self.pontuacao,
            "critico": self.critico,
            "sinais": [
                {
                    "id": a.sinal.id,
                    "titulo": a.sinal.titulo,
                    "explicacao": a.sinal.explicacao,
                    "peso": a.sinal.peso,
                    "critico": a.sinal.critico,
                    "trechos": [self.texto[i:f] for i, f in a.trechos],
                }
                for a in self.achados
            ],
            "combinacoes": [{"id": c.id, "titulo": c.titulo, "explicacao": c.explicacao, "bonus": c.bonus} for c in self.combos],
            "pontos_tranquilizadores": self.positivos,
            "links": self.links,
            "golpes_relacionados": [{"id": g["id"], "titulo": g["titulo"], "regra_de_ouro": g["regra_de_ouro"]} for g in self.golpes_relacionados],
            "recomendacoes": self.recomendacoes,
        }


# ---------------------------------------------------------------------------
# Motor
# ---------------------------------------------------------------------------


def _detectar(sinal: Sinal, norm: str) -> list[tuple[int, int]]:
    trechos: list[tuple[int, int]] = []
    ctx_re = re.compile(sinal.contexto) if sinal.contexto else None
    for padrao in sinal.padroes:
        for m in re.finditer(padrao, norm):
            if sinal.checa_negacao and _negado(norm, m.start()):
                continue
            if ctx_re is None:
                trechos.append(m.span())
                continue
            ini_j, fim_j = max(0, m.start() - sinal.janela), min(len(norm), m.end() + sinal.janela)
            for c in ctx_re.finditer(norm, ini_j, fim_j):
                if c.span() == m.span():
                    continue
                if sinal.checa_negacao and _negado(norm, c.start()):
                    continue
                trechos.extend([m.span(), c.span()])
                break
    return sorted(set(trechos))


def analisar(texto: str) -> Resultado:
    texto = (texto or "")[:LIMITE_CARACTERES]
    norm = normalizar(texto)

    achados: dict[str, Achado] = {}
    for sinal in SINAIS:
        trechos = _detectar(sinal, norm)
        if trechos:
            achados[sinal.id] = Achado(sinal, trechos)

    # Links
    links = []
    for m in _URL_RE.finditer(norm):
        url_norm = m.group(1).rstrip(".,;:)!?")
        span = (m.start(1), m.start(1) + len(url_norm))
        info = analisar_link(texto[span[0]:span[1]].lower())
        links.append(info)
        ids = ["link"] + info["problemas"] if not info["oficial"] else []
        for sid in ids:
            achados.setdefault(sid, Achado(SINAIS_LINK[sid])).trechos.append(span)

    # O telefone sozinho quase não pesa; não o mostramos como alerta isolado
    # quando nada mais foi encontrado.
    if set(achados) == {"telefone"}:
        achados.clear()

    presentes = set(achados)
    if "link_mencionado" in presentes or any(k.startswith("link_") for k in presentes):
        presentes.add("link")
    combos = [c for c in COMBOS if all(presentes & set(grupo) for grupo in c.requer)]

    positivos = []
    for padrao, descricao in POSITIVOS:
        if re.search(padrao, norm):
            positivos.append(descricao)

    pontuacao = sum(a.sinal.peso for a in achados.values()) + sum(c.bonus for c in combos)
    pontuacao -= min(16, 8 * len(positivos))
    critico = any(a.sinal.critico for a in achados.values()) or any(c.critico for c in combos)
    if critico:
        pontuacao = max(pontuacao, 90)
    pontuacao = max(0, min(100, pontuacao))

    if critico or pontuacao >= 60:
        veredito = "golpe"
    elif pontuacao >= 30:
        veredito = "suspeito"
    elif pontuacao >= 10:
        veredito = "atencao"
    else:
        veredito = "sem_sinais"

    # Golpes relacionados: conta as "votações" de sinais e combinações.
    votos: dict[str, int] = {}
    for a in achados.values():
        for g in a.sinal.golpes:
            votos[g] = votos.get(g, 0) + a.sinal.peso
    for c in combos:
        for g in c.golpes:
            votos[g] = votos.get(g, 0) + c.bonus * 2
    relacionados = [base.golpe_por_id(g) for g, _ in sorted(votos.items(), key=lambda x: -x[1])[:3]]
    relacionados = [g for g in relacionados if g]

    ordem = sorted(achados.values(), key=lambda a: (-a.sinal.critico, -a.sinal.peso))
    recomendacoes: list[str] = []
    for a in ordem:
        if a.sinal.recomendacao not in recomendacoes:
            recomendacoes.append(a.sinal.recomendacao)
    recomendacoes = recomendacoes[:5]
    recomendacoes.append("Na dúvida, confirme por um canal oficial que você mesmo procurou — nunca pelo contato que veio na mensagem.")

    return Resultado(
        texto=texto,
        veredito=veredito,
        pontuacao=pontuacao,
        achados=ordem,
        combos=combos,
        positivos=positivos,
        links=links,
        golpes_relacionados=relacionados,
        recomendacoes=recomendacoes,
    )
