"""Cotações diárias das cotas de fundos imobiliários: transforma os COTAHIST da B3 em uma tabela por ano.

Fonte: bvmf.bmfbovespa.com.br  COTAHIST_A<ano>.ZIP (um arquivo por ano, republicado todo dia útil no ano corrente).

Uso:  python3 gerar_cotacoes.py <pasta_com_COTAHIST> <base/cotacoes> [ano ...]
Sem anos, converte todos os COTAHIST da pasta. A rotina diária passa só o ano corrente.

Saída, uma linha por código e por pregão, em ordem de data e código:
    data,codigo,isin,abertura,maxima,minima,fechamento,volume,negocios,quantidade
  - ano fechado:   <ano>.csv.gz      (um arquivo, não muda mais)
  - ano corrente:  <ano>-<mês>.csv   (um por mês, em texto: a cada dia só o mês corrente ganha linhas)
Só o mercado à vista (tipo 010), papéis cujo ISIN é de cota de fundo (letras "CTF") e código terminado
em 11. O ISIN liga a cota ao informe do fundo na CVM. Preços em reais, como negociados no dia.
"""
import datetime as dt
import glob
import gzip
import os
import re
import sys
import zipfile

PASTA, SAIDA = sys.argv[1], sys.argv[2]
ANOS = [int(a) for a in sys.argv[3:]] or sorted(
    int(m.group(1)) for m in (re.fullmatch(r"COTAHIST_A(\d{4})\.ZIP", f, re.I) for f in os.listdir(PASTA)) if m)
os.makedirs(SAIDA, exist_ok=True)


def num(b, casas=2):
    s = str(int(b))
    if casas == 0:
        return s
    s = s.rjust(casas + 1, "0")
    return (s[:-casas] + "." + s[-casas:]).rstrip("0").rstrip(".")


for ano in ANOS:
    z = zipfile.ZipFile(f"{PASTA}/COTAHIST_A{ano}.ZIP")
    linhas = []
    with z.open(z.namelist()[0]) as f:
        for raw in f:
            if raw[:2] != b"01" or raw[24:27] != b"010" or raw[236:239] != b"CTF":
                continue
            cod = raw[12:24].decode().strip()
            if not re.fullmatch(r"[A-Z0-9]{4}11", cod):
                continue
            d = raw[2:10].decode()
            linhas.append((f"{d[:4]}-{d[4:6]}-{d[6:]}", cod, raw[230:242].decode(), num(raw[56:69]), num(raw[69:82]),
                           num(raw[82:95]), num(raw[108:121]), num(raw[170:188]), num(raw[147:152], 0), num(raw[152:170], 0)))
    linhas.sort()
    cab = "data,codigo,isin,abertura,maxima,minima,fechamento,volume,negocios,quantidade\n"
    if ano < dt.date.today().year:
        with open(f"{SAIDA}/{ano}.csv.gz", "wb") as bruto, gzip.GzipFile(fileobj=bruto, mode="wb", mtime=0) as g:
            g.write((cab + "".join(",".join(l) + "\n" for l in linhas)).encode())
        for velho in glob.glob(f"{SAIDA}/{ano}-??.csv"):
            os.remove(velho)
    else:
        for mes in sorted({l[0][:7] for l in linhas}):
            texto = cab + "".join(",".join(l) + "\n" for l in linhas if l[0][:7] == mes)
            destino = f"{SAIDA}/{mes}.csv"
            if not os.path.exists(destino) or open(destino, encoding="utf-8").read() != texto:
                open(destino, "w", encoding="utf-8").write(texto)
    print(ano, len(linhas), "linhas", linhas[-1][0] if linhas else "", file=sys.stderr)
