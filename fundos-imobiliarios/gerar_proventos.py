"""Rendimentos e amortizações dos fundos imobiliários, um a um, a partir dos avisos do fundos.net (B3).

Fonte: fnet.bmfbovespa.com.br, "Aviso aos Cotistas - Estruturado", tipo "Rendimentos e Amortizações".
Cada aviso é uma ficha padronizada que o administrador preenche: código, data-base, valor por cota,
data de pagamento e período de referência.

Uso:  python3 gerar_proventos.py <base/proventos.csv> [meses para trás, padrão 2]
A tabela é só acrescentada: avisos já lidos (coluna id) não são baixados de novo. Na primeira carga,
passar 14 ou mais meses. Saída, uma linha por aviso e por tipo (R rendimento, A amortização):
    id,entrega,cnpj,isin,codigo,tipo,data_base,valor,pagamento,periodo,isento
"""
import csv
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

SAIDA = sys.argv[1]
MESES = int(sys.argv[2]) if len(sys.argv) > 2 else 2
B = "https://fnet.bmfbovespa.com.br/fnet/publico/"
CAB = ["id", "entrega", "cnpj", "isin", "codigo", "tipo", "data_base", "valor", "pagamento", "periodo", "isento"]


def baixar(url, tentativas=5):
    for k in range(tentativas):
        r = subprocess.run(["curl", "-sS", "--http1.1", "-m", "60", "-A", "Mozilla/5.0", url], capture_output=True)
        if r.returncode == 0 and r.stdout and b"Just a moment" not in r.stdout[:2000]:
            return r.stdout.decode("utf-8", "ignore")
        time.sleep(3 + 5 * k)
    raise RuntimeError("sem resposta: " + url)


def iso(d):
    m = re.fullmatch(r"\s*(\d{2})/(\d{2})/(\d{4}).*", d or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


def numero(v):
    v = (v or "").strip().replace(".", "").replace(",", ".")
    try:
        return repr(float(v)) if v else ""
    except ValueError:
        return ""


def texto(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()


def ler_aviso(item):
    t = baixar(f"{B}exibirDocumento?id={item['id']}&cvm=true")
    campo = lambda rot: (re.search(rot + r"\s*:?\s*</span></td><td[^>]*>(.*?)</td>", t, re.S) or [None, ""])[1]
    cnpj, isin, cod = texto(campo("CNPJ do Fundo")), texto(campo(r"C&oacute;digo ISIN")), texto(campo(r"C&oacute;digo de negocia&ccedil;&atilde;o"))

    def linha(rot):
        m = re.search(r"<td colspan=\"4\">\s*" + rot + r".*?</td>(.*?)</tr>", t, re.S)
        cel = [texto(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", m.group(1), re.S)] if m else []
        return (cel + ["", ""])[:2]
    base, valor, pag, per, isento = linha("Data-base"), linha("Valor do provento"), linha("Data do pagamento"), linha("Per&iacute;odo de refer"), linha("Rendimento isento")
    saida = []
    for k, tipo in enumerate("RA"):
        if numero(valor[k]):
            saida.append([str(item["id"]), iso(item["dataEntrega"]), cnpj, isin, cod, tipo, iso(base[k]), numero(valor[k]), iso(pag[k]), per[k], isento[0] if tipo == "R" else ""])
    return saida or [[str(item["id"]), iso(item["dataEntrega"]), cnpj, isin, cod, "-", "", "", "", "", ""]]


linhas = list(csv.reader(open(SAIDA, encoding="utf-8")))[1:] if os.path.exists(SAIDA) else []
vistos = {l[0] for l in linhas}
hoje = dt.date.today()
fila = []
for m in range(MESES):
    ano, mes = hoje.year, hoje.month - m
    while mes < 1:
        ano, mes = ano - 1, mes + 12
    ini = dt.date(ano, mes, 1)
    fim = (dt.date(ano + (mes == 12), mes % 12 + 1, 1) - dt.timedelta(days=1))
    s = 0
    while True:
        j = json.loads(baixar(f"{B}pesquisarGerenciadorDocumentosDados?d=1&s={s}&l=200&o%5B0%5D%5BdataEntrega%5D=desc&tipoFundo=1"
                              f"&idCategoriaDocumento=14&idTipoDocumento=41&idEspecieDocumento=0&dataInicial={ini:%d/%m/%Y}&dataFinal={fim:%d/%m/%Y}"))
        # situação "A" = ativo; os cancelados e substituídos ficam de fora
        fila += [x for x in j["data"] if str(x["id"]) not in vistos and x.get("situacaoDocumento") == "A"]
        s += 200
        if s >= j["recordsFiltered"]:
            break
    print(f"{ini:%Y-%m}: {j['recordsFiltered']} avisos, fila {len(fila)}", file=sys.stderr, flush=True)

novos, falhas = [], 0


def tentar(item):
    try:
        return ler_aviso(item)
    except Exception as e:  # um aviso que não abre não derruba a carga; fica para a próxima rodada
        print("falhou", item["id"], e, file=sys.stderr)
        return None


with ThreadPoolExecutor(3) as ex:
    for k, r in enumerate(ex.map(tentar, fila)):
        if r is None:
            falhas += 1
        else:
            novos += r
        if k % 500 == 499:
            print(k + 1, "lidos", file=sys.stderr, flush=True)
linhas = sorted(linhas + novos, key=lambda l: (l[1], int(l[0]), l[5]))
os.makedirs(os.path.dirname(SAIDA) or ".", exist_ok=True)
with open(SAIDA, "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(CAB)
    w.writerows(linhas)
print(f"{len(novos)} linhas novas, {falhas} falhas, {len(linhas)} no total", file=sys.stderr)
