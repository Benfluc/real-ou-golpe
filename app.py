"""Real ou Golpe? — aplicação web (Flask).

Executar:
    pip install -r requirements.txt
    python app.py
e abrir http://127.0.0.1:5000
"""

from __future__ import annotations

import hashlib
import os

from flask import Flask, abort, jsonify, render_template, request

from realgolpe import alertas, analisador, base


def versao_do_css(pasta_estatica: str) -> str:
    """Número de versão para o link do CSS (evita cache antigo).

    Localmente, usa o hash do arquivo. Na Vercel, a pasta public/ fica só na
    CDN e NÃO vai junto com a função Python — o arquivo não existe aqui. Nesse
    caso usa o commit do deploy, que também muda a cada publicação.
    """
    try:
        with open(os.path.join(pasta_estatica, "style.css"), "rb") as arquivo:
            return hashlib.md5(arquivo.read()).hexdigest()[:10]
    except OSError:
        return (os.environ.get("VERCEL_GIT_COMMIT_SHA") or os.environ.get("VERCEL_DEPLOYMENT_ID") or "1")[:10]


def criar_app() -> Flask:
    # Os arquivos estáticos ficam em public/: na Vercel eles são servidos direto
    # pela CDN (em /static/...); localmente, o próprio Flask os entrega.
    app = Flask(__name__, static_folder="public/static", static_url_path="/static")
    app.config["JSON_AS_ASCII"] = False
    app.json.ensure_ascii = False

    versao_css = versao_do_css(app.static_folder)

    @app.context_processor
    def globais():
        return {
            "versao_css": versao_css,
            "categorias": base.categorias(),
            "categorias_por_id": base.categorias_por_id(),
            "atualizado_em": base.carregar_catalogo()["atualizado_em"],
            "pagina": request.endpoint,
        }

    # ------------------------------------------------------------- páginas
    @app.route("/", methods=["GET", "POST"])
    def verificar():
        texto = request.form.get("texto", "") if request.method == "POST" else ""
        resultado = analisador.analisar(texto) if texto.strip() else None
        rotulos = {"numero-novo": "Número novo", "falsa-central": "Falsa central",
                   "link-ganhei-testa-ai": "Ganhei, testa aí", "cnh-multa": "Multa do Detran"}
        exemplos = [{**base.golpe_por_id(g), "rotulo": r} for g, r in rotulos.items() if base.golpe_por_id(g)]
        return render_template(
            "verificar.html",
            texto=texto,
            resultado=resultado,
            exemplos=exemplos,
            limite=analisador.LIMITE_CARACTERES,
        )

    @app.route("/golpes")
    def catalogo():
        termo = request.args.get("q", "")
        categoria = request.args.get("categoria", "")
        lista = base.buscar_golpes(termo, categoria)
        return render_template("golpes.html", golpes=lista, termo=termo, categoria=categoria,
                               total=len(base.golpes()))

    @app.route("/golpes/<golpe_id>")
    def golpe(golpe_id: str):
        item = base.golpe_por_id(golpe_id)
        if not item:
            abort(404)
        mesmos = [g for g in base.golpes() if g["categoria"] == item["categoria"] and g["id"] != golpe_id]
        return render_template("golpe.html", golpe=item, relacionados=mesmos[:3])

    @app.route("/dicas")
    def dicas():
        return render_template("dicas.html", dicas=base.carregar_dicas())

    @app.route("/quiz")
    def quiz():
        return render_template("quiz.html")

    @app.route("/alertas")
    def pagina_alertas():
        return render_template("alertas.html", noticias=alertas.alertas_recentes(limite=30))

    @app.route("/sobre")
    def sobre():
        return render_template("sobre.html", n_sinais=len(analisador.SINAIS), n_combos=len(analisador.COMBOS),
                               n_golpes=len(base.golpes()),
                               estatisticas=base.carregar_catalogo().get("estatisticas", []))

    # ----------------------------------------------------------------- API
    @app.post("/api/verificar")
    def api_verificar():
        dados = request.get_json(silent=True) or {}
        texto = dados.get("texto") or request.form.get("texto", "")
        if not texto.strip():
            return jsonify({"erro": "Envie o campo 'texto' com a mensagem a ser analisada."}), 400
        return jsonify(analisador.analisar(texto).para_dict())

    @app.get("/api/golpes")
    def api_golpes():
        return jsonify(base.buscar_golpes(request.args.get("q", ""), request.args.get("categoria", "")))

    @app.get("/api/quiz")
    def api_quiz():
        return jsonify(base.carregar_quiz())

    @app.get("/api/alertas")
    def api_alertas():
        itens = alertas.alertas_recentes()
        return jsonify([{**n, "data": n["data"].isoformat() if n["data"] else None} for n in itens])

    @app.errorhandler(404)
    def nao_encontrado(_):
        return render_template("404.html"), 404

    return app


app = criar_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=os.environ.get("FLASK_DEBUG") == "1")
