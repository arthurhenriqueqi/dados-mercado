"""Screener de fundos imobiliários: junta os informes da CVM, as cotações da B3 e os avisos de rendimento.

Fontes (todas públicas):
  - CVM dados abertos, FII/DOC: informe mensal (2016 em diante), trimestral e anual. São os mesmos
    documentos que o administrador entrega no fundos.net, já em tabela.
  - B3 COTAHIST, convertido por gerar_cotacoes.py em base/cotacoes/.
  - fundos.net, avisos de rendimento, lidos por gerar_proventos.py em base/proventos.csv.

Uso:  python3 gerar_fiis.py <pasta com os zips da CVM> <pasta de saída>
Lê base/cotacoes/ e base/proventos.csv ao lado deste arquivo. Grava na saída:
  dados.json           uma linha por fundo negociado, com todos os indicadores do screener
  fichas/<0..9>.json   o detalhe de cada fundo (histórico mensal, imóveis, inquilinos, carteira, rendimentos)
"""
import collections
import csv
import datetime as dt
import glob
import gzip
import io
import json
import os
import re
import sys
import unicodedata
import zipfile

CVM, SAIDA = sys.argv[1], sys.argv[2]
AQUI = os.path.dirname(os.path.abspath(__file__))
csv.field_size_limit(10 ** 9)


def f(v):
    try:
        return float(v) if v not in ("", None) else None
    except ValueError:
        return None


def fr(v):
    """Percentual da CVM como fração. Alguns fundos preenchem 5 para dizer 5%."""
    x = f(v)
    if x is None:
        return None
    return x / 100 if abs(x) > 1.5 else x


def arr(x, n=4):
    return None if x is None else round(x, n)


def tabelas(tipo, anos):
    """Lê os csv de dentro dos zips e devolve {nome da tabela: [linhas]}, só a última versão de cada entrega."""
    saida = collections.defaultdict(list)
    for ano in anos:
        caminho = f"{CVM}/inf_{tipo}_fii_{ano}.zip"
        if not os.path.exists(caminho):
            continue
        z = zipfile.ZipFile(caminho)
        for nome in z.namelist():
            chave = re.sub(rf"inf_{tipo}_fii_|_\d{{4}}\.csv", "", nome)
            linhas = list(csv.DictReader(io.TextIOWrapper(z.open(nome), encoding="latin1"), delimiter=";"))
            for l in linhas:              # até 2023 as colunas se chamavam CNPJ_Fundo e Nome_Fundo
                if "CNPJ_Fundo" in l:
                    l["CNPJ_Fundo_Classe"] = l.pop("CNPJ_Fundo")
                if "Nome_Fundo" in l:
                    l["Nome_Fundo_Classe"] = l.pop("Nome_Fundo")
            saida[chave] += linhas
    ultima = {}
    for l in saida["geral"]:
        k = (l["CNPJ_Fundo_Classe"], l["Data_Referencia"])
        ultima[k] = max(ultima.get(k, 0), int(l["Versao"] or 0))
    return {n: [l for l in ls if int(l["Versao"] or 0) == ultima.get((l["CNPJ_Fundo_Classe"], l["Data_Referencia"]))] for n, ls in saida.items()}


# ---------------------------------------------------------------- cotações
cot = collections.defaultdict(list)      # isin -> [(data, codigo, fechamento, volume, negocios, maxima, minima)]
arquivos = sorted(glob.glob(f"{AQUI}/base/cotacoes/*.csv.gz")) + sorted(glob.glob(f"{AQUI}/base/cotacoes/*.csv"))
for a in arquivos:
    ab = gzip.open(a, "rt", encoding="utf-8") if a.endswith(".gz") else open(a, encoding="utf-8")
    with ab as fh:
        next(fh)
        for l in fh:
            d, cod, isin, _, mx, mn, fe, vol, neg, _ = l.rstrip("\n").split(",")
            if float(fe) > 0:
                cot[isin].append((d, cod, float(fe), float(vol), int(neg), float(mx), float(mn)))
ULT_PREGAO = max(v[-1][0] for v in cot.values())
print("cotações até", ULT_PREGAO, len(cot), "papéis", file=sys.stderr)

# ---------------------------------------------------------------- avisos de rendimento
prov = collections.defaultdict(list)     # isin -> [(data_base, valor, pagamento, tipo, periodo)]
ULT_AVISO = ""
isin_aviso = {}                          # cnpj -> isin informado no aviso mais recente
if os.path.exists(f"{AQUI}/base/proventos.csv"):
    vistos = set()
    for l in csv.DictReader(open(f"{AQUI}/base/proventos.csv", encoding="utf-8")):
        ULT_AVISO = max(ULT_AVISO, l["entrega"])
        if l["isin"] in cot:
            isin_aviso[l["cnpj"]] = l["isin"]
        k = (l["isin"], l["tipo"], l["data_base"], l["valor"])
        if l["tipo"] in "RA" and l["valor"] and l["data_base"] and k not in vistos:
            vistos.add(k)
            prov[l["isin"]].append((l["data_base"], float(l["valor"]), l["pagamento"], l["tipo"], l["periodo"]))
    for v in prov.values():
        v.sort()

# ---------------------------------------------------------------- informes
ANO = int(ULT_PREGAO[:4])
men = tabelas("mensal", range(2016, ANO + 1))
tri = tabelas("trimestral", (ANO - 1, ANO))
anu = tabelas("anual", (ANO - 1, ANO))

mensal = collections.defaultdict(dict)   # cnpj -> {mes: {campos}}
for nome in ("geral", "complemento", "ativo_passivo"):
    for l in men[nome]:
        mensal[l["CNPJ_Fundo_Classe"]].setdefault(l["Data_Referencia"][:7], {}).update(l)
ULT_MES = max(m for d in mensal.values() for m in d)
# só fundos com cota negociada nos últimos 45 dias; quando dois fundos informam o mesmo ISIN, vale o de mais cotistas
limite = (dt.date.fromisoformat(ULT_PREGAO) - dt.timedelta(days=45)).isoformat()
por_isin = {}
for cnpj, meses in mensal.items():
    m = max(meses)
    if m < f"{ANO - 1}-12":
        continue
    isin = meses[m].get("Codigo_ISIN", "").strip()
    if isin not in cot or cot[isin][-1][0] < limite:
        isin = isin_aviso.get(cnpj, isin)
    if isin in cot and cot[isin][-1][0] >= limite:
        if isin not in por_isin or (f(meses[m].get("Total_Numero_Cotistas")) or 0) > (f(mensal[por_isin[isin]][max(mensal[por_isin[isin]])].get("Total_Numero_Cotistas")) or 0):
            por_isin[isin] = cnpj
print("fundos com cota negociada:", len(por_isin), "| informe mensal até", ULT_MES, file=sys.stderr)


def por_cnpj(linhas):
    d = collections.defaultdict(lambda: collections.defaultdict(list))
    for l in linhas:
        d[l["CNPJ_Fundo_Classe"]][l["Data_Referencia"]].append(l)
    return d


TRI = {n: por_cnpj(ls) for n, ls in tri.items()}
ANU = {n: por_cnpj(ls) for n, ls in anu.items()}

# ---------------------------------------------------------------- nomes, tipo e segmento
LIXO = (r"\b(FUNDO DE INVESTIMENTO IMOBILI[AÁ]RIO|FUNDO DE INVESTIMENTO|FDO\.? DE INV\.? IMOB\.?|FDO INV IMOB|FUNDO INVESTIMENTO IMOBILIARIO|"
        r"INVESTIMENTO IMOBILI[AÁ]RIO|RESPONSABILIDADE LIMITADA|RESP\.? LIMITAD\w*|RESP\.? LIM\w*|RESP LTDA|DE RESP|FUNDO DE INVES\w*|FUNDO INVESTIMENTO|"
        r"FII|FI IMOBILI[AÁ]RIO|RL|CLASSE [UÚ]NICA|CLASSE)\b")
MINUSC = {"de", "da", "do", "das", "dos", "e", "em"}
SIGLAS = {"CRI", "FOF", "BTG", "XP", "RBR", "TRX", "VBI", "JHSF", "BB", "CSHG", "HSI", "RB", "JS", "SP", "RJ", "II", "III", "IV", "TG", "JPP", "GGR", "CR", "HG", "KNRI", "ESG", "FII", "TRX", "HGI", "BRC", "RE", "REC", "LOG", "CD", "BR", "TVM", "DI", "IPCA", "CDI", "HY", "FL", "BLP", "SPX", "MG", "NE", "PVBI", "GLP", "LGCP", "WHG", "TJK", "ICRED", "AZ", "EQI", "NCH", "SNEL", "SNAG", "KISU", "GTIS", "OAB", "BV", "MB", "SJ", "AF", "LIFE", "ITAU", "BTGP", "AJ", "AD", "BM", "BC", "BRPR", "IC", "VBI", "JFL", "LOG", "SC", "CX", "RBR", "HGLG", "FOF", "VGI", "VGH", "RZ", "RZAK", "CSHG", "BRL", "JPM", "TB", "GP", "MAC", "SDI", "LLC"}


def nome_curto(n):
    n = re.sub(LIXO, " ", n.upper())
    n = re.sub(r"[-–.,]+(\s|$)", " ", n)
    n = re.sub(r"\s+", " ", n).strip(" -")
    n = re.sub(r"( (DE|DA|DO|E|EM))+$", "", n)
    pal = [p if p in SIGLAS or re.search(r"\d", p) else (p.lower() if p.lower() in MINUSC and i else p.capitalize()) for i, p in enumerate(n.split())]
    return " ".join(pal)[:48] or n


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").upper()


SEG_CVM = {"Logística": "Logística", "Shoppings": "Shoppings", "Escritórios": "Lajes corporativas", "Residencial": "Residencial",
           "Hospital": "Hospitais", "Hotel": "Hotéis", "Varejo": "Varejo", "Educacional": "Educacional"}
SEG_NOME = (("Logística", r"\bLOG|LOGISTIC|GALPO|INDUSTRIAL|CONDOMINIOS LOG"), ("Shoppings", r"SHOPPING|MALL"),
            ("Lajes corporativas", r"OFFICE|CORPORAT|ESCRITORIO|LAJES|TOWER|EDIFICIO"), ("Varejo", r"VAREJO|RENDA URBANA|RETAIL"),
            ("Agências bancárias", r"AGENCIAS|BANCARI"), ("Hotéis", r"HOTEL|HOTEIS"), ("Hospitais", r"HOSPITAL|SAUDE"),
            ("Educacional", r"EDUCAC|UNIVERSI"), ("Residencial", r"RESIDENC|MORADIA"), ("Agro", r"AGRO|TERRAS"),
            ("Cemitérios", r"CEMITER"))
IMOVEIS = ("Terrenos", "Imoveis_Renda_Acabados", "Imoveis_Renda_Construcao", "Imoveis_Venda_Acabados", "Imoveis_Venda_Construcao", "Outros_Direitos_Reais")
SOCIED = ("Acoes_Sociedades_Atividades_FII", "Cotas_Sociedades_Atividades_FII")
PAPEL = ("CRI", "CRI_CRA", "Letras_Hipotecarias", "LCI", "LCI_LCA", "LIG", "Debentures", "Cedulas_Debentures", "Notas_Promissorias", "FDIC")
OUTROS = ("Acoes", "Fundo_Acoes", "FIP", "Outras_Cotas_FI", "CEPAC", "Bonus_Subscricao", "Certificados_Deposito_Valores_Mobiliarios", "Outros_Valores_Mobliarios")


def soma(l, campos):
    return sum(f(l.get(c)) or 0 for c in campos)


def composicao(l):
    c = {"imoveis": soma(l, IMOVEIS) + soma(l, SOCIED), "papel": soma(l, PAPEL), "fii": soma(l, ("FII",)), "outros": soma(l, OUTROS),
         "caixa": f(l.get("Total_Necessidades_Liquidez")) or 0, "receber": f(l.get("Valores_Receber")) or 0}
    if c["imoveis"] == 0 and (f(l.get("Direitos_Bens_Imoveis")) or 0) > 0:
        c["imoveis"] = f(l.get("Direitos_Bens_Imoveis"))
    return c


def classificar(c, l, nome):
    inv = c["imoveis"] + c["papel"] + c["fii"] + c["outros"]
    if inv <= 0:
        return "Outros", "Sem carteira informada"
    p = {k: c[k] / inv for k in ("imoveis", "papel", "fii", "outros")}
    n = sem_acento(nome)
    if p["imoveis"] >= 0.6:
        venda = soma(l, ("Imoveis_Venda_Acabados", "Imoveis_Venda_Construcao", "Imoveis_Renda_Construcao", "Terrenos"))
        seg = SEG_CVM.get(l.get("Segmento_Atuacao", ""))
        for s, padrao in SEG_NOME:
            if re.search(padrao, n):
                seg = s
                break
        if not seg and venda > 0.5 * c["imoveis"]:
            seg = "Desenvolvimento"
        return "Tijolo", seg or "Híbrido e outros"
    if p["papel"] >= 0.6:
        return "Papel", "Recebíveis (CRI)"
    if p["fii"] >= 0.6:
        return "Fundo de fundos", "Fundo de fundos"
    maiores = sorted(p, key=p.get, reverse=True)[:2]
    rot = {"imoveis": "imóveis", "papel": "recebíveis", "fii": "cotas de fundos", "outros": "outros ativos"}
    return "Misto", f"{rot[maiores[0]].capitalize()} e {rot[maiores[1]]}"


# ---------------------------------------------------------------- por fundo
def fatores(serie):
    """Desdobramentos e grupamentos: salto de preço de um dia para o outro perto de uma razão inteira."""
    ev = []
    for k in range(1, len(serie)):
        r = serie[k][2] / serie[k - 1][2]
        if r < 0.52 or r > 1.9:
            alvo = round(1 / r) if r < 1 else round(r)
            if alvo >= 2 and abs((1 / r if r < 1 else r) / alvo - 1) < 0.12:
                ev.append((serie[k][0], 1 / alvo if r < 1 else alvo))
    return ev


def fator_em(ev, data):
    """Multiplicador que traz um valor por cota da data para a base de hoje."""
    x = 1.0
    for d, r in ev:
        if data < d:
            x *= r
    return x


def variacao(serie_aj, dias):
    alvo = (dt.date.fromisoformat(serie_aj[-1][0]) - dt.timedelta(days=dias)).isoformat()
    antes = [p for d, p in serie_aj if d <= alvo]
    return serie_aj[-1][1] / antes[-1] - 1 if antes else None


fundos, fichas = [], {}
HOJE = dt.date.fromisoformat(ULT_PREGAO)
for isin, cnpj in sorted(por_isin.items()):
    meses = mensal[cnpj]
    m = max(meses)
    u = meses[m]
    serie = cot[isin]
    cod = serie[-1][1]
    serie = [s for s in serie if s[1] == cod] or serie
    ev = fatores(serie)
    aj = [(s[0], s[2] * fator_em(ev, s[0])) for s in serie]
    preco, data_p = serie[-1][2], serie[-1][0]
    janela = [s for s in serie if s[0] > (HOJE - dt.timedelta(days=365)).isoformat()]
    aj12 = [p for d, p in aj if d > (HOJE - dt.timedelta(days=365)).isoformat()]
    ult21 = serie[-21:]
    pregoes30 = len({s[0] for s in serie if s[0] > (HOJE - dt.timedelta(days=30)).isoformat()})
    cotas, pl, vp = f(u.get("Cotas_Emitidas")), f(u.get("Patrimonio_Liquido")), f(u.get("Valor_Patrimonial_Cotas"))
    if cotas and pl and (not vp or abs(vp * cotas / pl - 1) > 0.05):
        vp = pl / cotas
    ativo = f(u.get("Valor_Ativo"))
    comp = composicao(u)
    nome = u.get("Nome_Fundo_Classe", "")
    tipo, seg = classificar(comp, u, nome)

    # --- rendimentos: avisos do fundos.net; sem aviso, estimativa pelo informe mensal (yield do mês x valor patrimonial)
    avisos = [(d, v * fator_em(ev, d), pg, t, per) for d, v, pg, t, per in prov.get(isin, [])]
    rend_av = [a for a in avisos if a[3] == "R"]
    est = []                              # (mes, valor por cota na base de hoje)
    ordenados = sorted(meses)
    for k, mm in enumerate(ordenados):
        l = meses[mm]
        dy, v0 = fr(l.get("Percentual_Dividend_Yield_Mes")), f(l.get("Valor_Patrimonial_Cotas"))
        c0, p0 = f(l.get("Cotas_Emitidas")), f(l.get("Patrimonio_Liquido"))
        if c0 and p0 and (not v0 or abs(v0 * c0 / p0 - 1) > 0.05):
            v0 = p0 / c0
        if dy is not None and v0 and 0 <= dy < 0.2:
            est.append((mm, dy * v0 * fator_em(ev, mm + "-28")))
    ha12 = (HOJE - dt.timedelta(days=365)).isoformat()
    r12 = [a for a in rend_av if a[0] > ha12]
    fonte = "aviso"
    if len(r12) >= 1:
        rend12, n12 = sum(a[1] for a in r12), len({a[0][:7] for a in r12})
        ult = r12[-1]
        rend_ult, rend_base, rend_pag = ult[1], ult[0], ult[2]
    else:
        fonte = "informe"
        e12 = est[-12:] if est and est[-1][0] >= f"{ANO - 1}-12" else []
        rend12, n12 = sum(v for _, v in e12), sum(1 for _, v in e12 if v > 0)
        rend_ult, rend_base, rend_pag = (e12[-1][1], e12[-1][0], "") if e12 else (None, "", "")
    if fonte == "informe" and rend12 and rend12 / preco > 0.6:
        rend12, n12, rend_ult, rend_base = 0, 0, None, ""
    amort12 = sum(a[1] for a in avisos if a[3] == "A" and a[0] > ha12)
    media12 = rend12 / n12 if n12 else None

    # --- trimestral: resultado, imóveis, contratos
    def ult_tri(nome_t):
        d = TRI.get(nome_t, {}).get(cnpj, {})
        return (max(d), d[max(d)]) if d else ("", [])
    dt_res, res = ult_tri("resultado_contabil_financeiro")
    res = res[0] if res else {}
    dt_im, imoveis = ult_tri("imovel")
    renda = [i for i in imoveis if "renda acabados" in i.get("Classe", "").lower()]
    abl = sum(f(i.get("Area")) or 0 for i in renda)
    vac = sum((f(i.get("Area")) or 0) * (fr(i.get("Percentual_Vacancia")) or 0) for i in renda) / abl if abl else None
    vac_obs = None
    if vac is not None and vac > 0.6 and (f(res.get("Receita_Aluguel_Investimento_Financeiro")) or 0) > 0:
        vac, vac_obs = None, "O fundo informou vacância acima de 60% recebendo aluguel; o campo parece trazer a ocupação."
    rec_im = sum(fr(i.get("Percentual_Receitas_FII")) or 0 for i in renda)
    inad = sum((fr(i.get("Percentual_Receitas_FII")) or 0) * (fr(i.get("Percentual_Inadimplencia")) or 0) for i in renda) / rec_im if rec_im else None
    maior_im = max((fr(i.get("Percentual_Receitas_FII")) or 0 for i in renda), default=None)
    _, compl = ult_tri("complemento")
    compl = compl[0] if compl else {}
    venc = {}
    for rot, faixas in (("ate12", ("Ate_3Meses", "3a6Meses", "6a9Meses", "9a12Meses")), ("de12a24", ("12a15Meses", "15a18Meses", "18a21Meses", "21a24Meses")),
                        ("de24a36", ("24a27Meses", "27a30Meses", "30a33Meses", "33a36Meses")), ("acima36", ("Acima_36Meses",)), ("indet", ("Indeterminado",))):
        venc[rot] = sum(fr(compl.get(f"Percentual_Vencimento_Receita_FII_Faixa_{x}")) or 0 for x in faixas)
    tem_venc = sum(venc.values()) > 0.01
    idx = {k: fr(compl.get(f"Percentual_Indexador_Receita_FII_{k}")) or 0 for k in ("IPCA", "IGPM", "INPC", "INCC")}
    # o rendimento declarado vem acumulado no semestre: no 2º e no 4º trimestre desconta-se o do trimestre anterior
    decl_tri = {}
    rcf = TRI.get("resultado_contabil_financeiro", {}).get(cnpj, {})
    ant = None
    for d in sorted(rcf):
        r0 = rcf[d][0]
        rt, ac, de = f(r0.get("Resultado_Trimestral_Liquido_Financeiro")), f(r0.get("Resultado_Financeiro_Liquido_Acumulado")), f(r0.get("Rendimentos_Declarados"))
        acumulado = rt is not None and ac is not None and abs(ac - rt) > 0.02 * max(abs(ac), abs(rt), 1)
        if de is None:
            decl_tri[d] = None
        elif acumulado:
            decl_tri[d] = de - ant if ant is not None and d[5:7] in ("06", "12") else None
        else:
            decl_tri[d] = de
        ant = de
    res_fin, rend_decl = f(res.get("Resultado_Trimestral_Liquido_Financeiro")), decl_tri.get(dt_res)
    aluguel = f(res.get("Receita_Aluguel_Investimento_Financeiro"))
    _, carteira = ult_tri("ativo")
    cart = collections.Counter()
    for a in carteira:
        cart[a.get("Tipo", "")] += 1
    valor_cart = sorted(((f(a.get("Valor")) or 0, a) for a in carteira), key=lambda x: -x[0])
    an = ANU.get("complemento", {}).get(cnpj, {})
    an = an[max(an)][0] if an else {}

    # --- histórico mensal (fecho do mês x informe do mês)
    fecho = {}
    for d, p in aj:
        fecho[d[:7]] = p
    hist = []
    cot12, tx12, rp12 = None, 0.0, 1.0
    for mm in ordenados:
        l = meses[mm]
        v0, c0, p0 = f(l.get("Valor_Patrimonial_Cotas")), f(l.get("Cotas_Emitidas")), f(l.get("Patrimonio_Liquido"))
        if c0 and p0 and (not v0 or abs(v0 * c0 / p0 - 1) > 0.05):
            v0 = p0 / c0
        v0 = v0 * fator_em(ev, mm + "-28") if v0 else None
        e = dict(est).get(mm)
        hist.append([mm, arr(fecho.get(mm), 2), arr(v0, 2), arr(e, 4), int(f(l.get("Total_Numero_Cotistas")) or 0) or None, round(p0) if p0 else None])
    ult12 = ordenados[-12:]
    for mm in ult12:
        tx12 += abs(fr(meses[mm].get("Percentual_Despesas_Taxa_Administracao")) or 0)
        rp = fr(meses[mm].get("Percentual_Rentabilidade_Patrimonial_Mes"))
        rp12 *= 1 + (rp if rp is not None and abs(rp) < 0.5 else 0)
    vp_antes = hist[-13][2] if len(hist) >= 13 else None
    cot_antes = f(meses[ordenados[-13]].get("Total_Numero_Cotistas")) if len(ordenados) >= 13 else None
    cotistas = f(u.get("Total_Numero_Cotistas"))
    obrig = soma(u, ("Obrigacoes_Aquisicao_Imoveis", "Obrigacoes_Securitizacao_Recebiveis"))
    passivo = f(u.get("Total_Passivo")) or 0
    v12 = variacao(aj, 365)
    vm = preco * cotas if cotas else None
    tijolo = tipo == "Tijolo" and abl > 0
    linha = {
        "t": cod, "nome": nome_curto(nome), "cnpj": cnpj, "tipo": tipo, "seg": seg,
        "gestor": (an.get("Nome_Gestor") or "").strip().title()[:40] or None, "adm": (u.get("Nome_Administrador") or "").strip().title()[:40],
        "gestao": u.get("Tipo_Gestao") or None, "publico": u.get("Publico_Alvo") or None, "inicio": u.get("Data_Funcionamento") or None,
        "p": preco, "data": data_p, "var_dia": arr(serie[-1][2] / serie[-2][2] - 1) if len(serie) > 1 and not (ev and ev[-1][0] == data_p) else None,
        "var_mes": arr(variacao(aj, 30)), "var_ano": arr(aj[-1][1] / [p for d, p in aj if d < f"{ANO}-01-01"][-1] - 1) if aj[0][0] < f"{ANO}-01-01" else None,
        "var_12m": arr(v12), "max52": arr(max(aj12), 2), "min52": arr(min(aj12), 2), "queda_max": arr(preco / max(aj12) - 1),
        "liq": round(sum(s[3] for s in ult21) / len(ult21)), "neg": round(sum(s[4] for s in ult21) / len(ult21)), "pregoes30": pregoes30,
        "vm": round(vm) if vm else None, "pl": round(pl) if pl else None, "vp": arr(vp, 2), "pvp": arr(preco / vp, 3) if vp and vp > 0 else None,
        "cotas": round(cotas) if cotas else None, "cotistas": round(cotistas) if cotistas else None,
        "cotistas_12m": arr(cotistas / cot_antes - 1) if cotistas and cot_antes and cot_antes >= 100 else None, "mes_informe": m,
        "rend": arr(rend_ult, 4), "rend_base": rend_base, "rend_pag": rend_pag, "rend_fonte": fonte,
        "rend12": arr(rend12, 4), "rend_meses": n12, "dy12": arr(rend12 / preco) if rend12 else None,
        "dy_ult": arr(rend_ult * 12 / preco) if rend_ult else None, "dy12_vp": arr(rend12 / vp) if rend12 and vp and vp > 0 else None,
        "rend_var": arr(rend_ult / media12 - 1) if rend_ult and media12 else None, "amort12": arr(amort12, 4) or None,
        "ret12": arr(v12 + (rend12 + amort12) / (preco / (1 + v12))) if v12 is not None and v12 > -1 else None,
        "rent_patr12": arr((vp + rend12 + amort12) / vp_antes - 1) if vp and vp_antes and vp_antes > 0 else None, "taxa12": arr(tx12, 5) if len(ult12) == 12 and 0 < tx12 <= 0.05 else None,
        "alav": arr(obrig / ativo) if ativo and obrig >= 0 else None, "passivo_pl": arr(passivo / pl) if pl and pl > 0 else None,
        "caixa": arr(comp["caixa"] / ativo) if ativo else None, "pct_imoveis": arr(comp["imoveis"] / ativo) if ativo else None,
        "pct_papel": arr(comp["papel"] / ativo) if ativo else None, "pct_fii": arr(comp["fii"] / ativo) if ativo else None,
        "pct_outros": arr(comp["outros"] / ativo) if ativo else None,
        "tri": dt_res or None, "res_cota": arr(res_fin / cotas, 4) if res_fin is not None and cotas else None,
        "decl_cota": arr(rend_decl / cotas, 4) if rend_decl is not None and cotas else None,
        "payout": arr(rend_decl / res_fin) if rend_decl and res_fin and res_fin > 0 and rend_decl / res_fin <= 5 else None,
        "n_imoveis": len(imoveis) or None, "abl": round(abl) if abl else None, "vacancia": arr(vac) if tijolo else None, "vac_obs": vac_obs,
        "inadimplencia": arr(inad) if tijolo and inad is not None and 0 <= inad <= 1 else None, "maior_imovel": arr(maior_im) if tijolo and maior_im and 0 < maior_im <= 1 else None,
        # por m² só quando a área informada é plausível (há fundo que informa hectare, e fundo com 80 m²)
        "vm_m2": round(vm / abl) if tijolo and vm and abl >= 1000 and comp["imoveis"] / (ativo or 1) > 0.6 and 200 <= vm / abl <= 100000 else None,
        "vp_m2": round(pl / abl) if tijolo and pl and abl >= 1000 and comp["imoveis"] / (ativo or 1) > 0.6 and 200 <= pl / abl <= 100000 else None,
        "aluguel_m2": arr(aluguel / 3 / abl, 2) if tijolo and aluguel and abl >= 1000 and 1 <= aluguel / 3 / abl <= 1000 else None,
        "venc_12m": arr(venc["ate12"]) if tem_venc else None, "venc_36m": arr(venc["acima36"]) if tem_venc else None,
        "idx_ipca": arr(idx["IPCA"]) if sum(idx.values()) > 0.01 else None, "idx_igpm": arr(idx["IGPM"]) if sum(idx.values()) > 0.01 else None,
        "n_cri": cart.get("CRI/CRA") or None, "n_fii": cart.get("FII") or None,
        "maior_ativo": arr(valor_cart[0][0] / pl) if valor_cart and pl and pl > 0 and valor_cart[0][0] / pl <= 1.2 else None,
    }
    fundos.append({k: v for k, v in linha.items() if v is not None})

    # --- ficha
    setores = collections.Counter()
    _, inq = ult_tri("imovel_renda_acabado_inquilino")
    for i in inq:
        setores[(i.get("Setor_Atuacao") or "Não informado").strip().capitalize()] += fr(i.get("Percentual_Receitas_FII")) or 0
    tris = []
    for d in sorted(TRI.get("resultado_contabil_financeiro", {}).get(cnpj, {})):
        r = TRI["resultado_contabil_financeiro"][cnpj][d][0]
        tris.append([d, arr(f(r.get("Resultado_Trimestral_Liquido_Financeiro")), 0), arr(decl_tri.get(d), 0),
                     arr(f(r.get("Receita_Aluguel_Investimento_Financeiro")), 0), arr(f(r.get("Resultado_Liquido_Total_Contabil")), 0)])
    fichas[cod] = {
        "nome_completo": nome.strip(), "isin": isin, "site": (u.get("Site") or "").strip() or None, "prazo": u.get("Prazo_Duracao") or None,
        "hist": hist, "eventos": [[d, r] for d, r in ev],
        "proventos": [[d, arr(v, 6), pg, t, per] for d, v, pg, t, per in avisos][-40:],
        "composicao": {k: round(v) for k, v in comp.items() if v}, "passivo": round(passivo), "obrigacoes": round(obrig),
        "data_imoveis": dt_im or None,
        "imoveis": [[(i.get("Nome_Imovel") or "").strip()[:60], (i.get("Endereco") or "").strip()[:90], i.get("Classe", ""), arr(f(i.get("Area")), 0),
                     arr(fr(i.get("Percentual_Vacancia"))), arr(fr(i.get("Percentual_Inadimplencia"))), arr(fr(i.get("Percentual_Receitas_FII")))]
                    for i in sorted(imoveis, key=lambda i: -(fr(i.get("Percentual_Receitas_FII")) or 0))[:80]],
        "setores": [[s, arr(v)] for s, v in setores.most_common(12) if v > 0],
        "vencimentos": {k: arr(v) for k, v in venc.items()} if tem_venc else None,
        "indexadores": {k: arr(v) for k, v in idx.items() if v} or None,
        "carteira": [[a.get("Tipo", ""), (a.get("Emissor") or a.get("Nome_Ativo") or "").strip()[:60], (a.get("Nome_Ativo") or a.get("Serie") or "").strip()[:30],
                      a.get("Data_Vencimento") or None, round(v)] for v, a in valor_cart[:25]],
        "n_carteira": len(carteira), "trimestres": tris,
    }

# ---------------------------------------------------------------- gravar
os.makedirs(f"{SAIDA}/fichas", exist_ok=True)
fundos.sort(key=lambda x: x["t"])
json.dump({"atualizado": {"cotacao": ULT_PREGAO, "informe_mensal": ULT_MES, "avisos": ULT_AVISO,
                          "trimestral": max((x["tri"] for x in fundos if "tri" in x), default="")}, "fundos": fundos},
          open(f"{SAIDA}/dados.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
grupos = collections.defaultdict(dict)
for cod, fi in fichas.items():
    grupos[sum(map(ord, cod)) % 10][cod] = fi
for g in range(10):
    json.dump(grupos[g], open(f"{SAIDA}/fichas/{g}.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(len(fundos), "fundos |", collections.Counter(x["tipo"] for x in fundos).most_common(), file=sys.stderr)
print("com aviso:", sum(1 for x in fundos if x.get("rend_fonte") == "aviso"), "| tamanho dados.json", os.path.getsize(f"{SAIDA}/dados.json") // 1024, "KB", file=sys.stderr)
