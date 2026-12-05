# Fundos imobiliários

Dados do screener de fundos imobiliários. Tudo vem de fonte pública e oficial; nenhum número é digitado à mão.

## De onde vem cada coisa

| Dado | Fonte | Frequência na fonte |
|---|---|---|
| Preço, volume, negócios | B3, arquivo COTAHIST | todo dia útil |
| Rendimento por cota, data-base e data de pagamento | fundos.net (B3), "Aviso aos Cotistas - Estruturado" | quando o fundo anuncia |
| Patrimônio, cotas, valor patrimonial, cotistas, composição do ativo, dívidas | CVM, informe mensal | mensal, com cerca de 45 dias de atraso |
| Imóveis, área, vacância, inadimplência, inquilinos, contratos, carteira, resultado | CVM, informe trimestral | trimestral |
| Gestor | CVM, informe anual | anual |

Os informes da CVM são os mesmos que o administrador entrega no fundos.net, já em tabela.
O que **não** está aqui é o que só existe no relatório gerencial em PDF de cada fundo (resultado do mês, reserva acumulada, taxa média da carteira de CRI, nome do inquilino).

## Como gerar

```bash
python3 gerar_cotacoes.py <pasta com COTAHIST_A<ano>.ZIP> base/cotacoes [ano]
```

```bash
python3 gerar_proventos.py base/proventos.csv 2
```

```bash
python3 gerar_fiis.py <pasta com os zips da CVM> .
```

## Arquivos

- `dados.json`: `{atualizado: {cotacao, informe_mensal, avisos, trimestral}, fundos: [...]}`. Uma linha por fundo com cota negociada nos últimos 45 dias. Campo ausente quer dizer "sem dado".
- `fichas/<0..9>.json`: detalhe de cada fundo, `{codigo: ficha}`. O grupo é `soma dos códigos dos caracteres do código % 10`.
- `base/cotacoes/`: cotações diárias desde 2016. `base/proventos.csv`: um aviso por linha.

### Campos de `fundos[]`

Frações são frações (0,093 = 9,3%). Valores em reais.

| Campo | O que é |
|---|---|
| `t`, `nome`, `cnpj` | código de negociação, nome curto, CNPJ |
| `tipo` | Tijolo, Papel, Fundo de fundos, Misto ou Outros. Calculado pela composição do ativo (60% ou mais numa classe) |
| `seg` | segmento. Para tijolo: Logística, Shoppings, Lajes corporativas, Varejo, Residencial, Hospitais, Hotéis, Educacional, Agências bancárias, Desenvolvimento, Agro, Cemitérios, Híbrido e outros |
| `gestor`, `adm`, `gestao`, `publico`, `inicio` | gestor, administrador, gestão Ativa ou Definida, público-alvo, início do fundo |
| `p`, `data` | último preço e a data dele |
| `var_dia`, `var_mes`, `var_ano`, `var_12m` | variação da cota (ajustada por desdobramento) |
| `max52`, `min52`, `queda_max` | máxima e mínima de 12 meses, distância da máxima |
| `liq`, `neg`, `pregoes30` | volume médio diário e negócios médios dos últimos 21 pregões; pregões com negócio em 30 dias |
| `vm`, `pl`, `vp`, `pvp` | valor de mercado, patrimônio líquido, valor patrimonial por cota, preço sobre valor patrimonial |
| `cotas`, `cotistas`, `cotistas_12m`, `mes_informe` | cotas emitidas, número de cotistas, variação em 12 meses, mês do informe usado |
| `rend`, `rend_base`, `rend_pag` | último rendimento por cota, data-base e data de pagamento |
| `rend_fonte` | `aviso` (valor exato do fundos.net) ou `informe` (estimado: yield do mês no informe x valor patrimonial) |
| `rend12`, `rend_meses` | soma dos rendimentos em 12 meses e em quantos meses houve pagamento |
| `dy12`, `dy_ult`, `dy12_vp` | rendimentos de 12 meses sobre o preço; último rendimento x 12 sobre o preço; 12 meses sobre o valor patrimonial |
| `rend_var` | último rendimento contra a média dos 12 meses |
| `amort12` | amortizações por cota em 12 meses |
| `ret12`, `rent_patr12` | retorno em 12 meses com rendimentos (pela cota de mercado e pela cota patrimonial) |
| `taxa12` | taxa de administração paga em 12 meses, sobre o patrimônio |
| `alav` | obrigações por compra de imóveis e por securitização, sobre o ativo |
| `passivo_pl` | passivo total sobre o patrimônio |
| `caixa`, `pct_imoveis`, `pct_papel`, `pct_fii`, `pct_outros` | fatias do ativo |
| `tri`, `res_cota`, `decl_cota`, `payout` | último trimestre; resultado financeiro por cota; rendimento declarado por cota; declarado sobre o resultado |
| `n_imoveis`, `abl`, `vacancia`, `inadimplencia`, `maior_imovel` | imóveis, área dos imóveis de renda prontos (m²), vacância ponderada pela área, inadimplência ponderada pela receita, peso do maior imóvel na receita |
| `vac_obs` | aviso quando a vacância informada é incoerente |
| `vm_m2`, `vp_m2`, `aluguel_m2` | valor de mercado e patrimonial por m², aluguel mensal recebido por m² |
| `venc_12m`, `venc_36m` | parte da receita com contrato vencendo em até 12 meses e depois de 36 |
| `idx_ipca`, `idx_igpm` | parte da receita reajustada por cada índice |
| `n_cri`, `n_fii`, `maior_ativo` | quantos CRIs e quantos fundos na carteira; maior ativo financeiro sobre o patrimônio |

### Campos da ficha

- `nome_completo`, `isin`, `site`, `prazo`
- `hist`: `[mês, fecho ajustado, valor patrimonial por cota, rendimento estimado por cota, cotistas, patrimônio]`, mensal desde 2016
- `eventos`: desdobramentos e grupamentos detectados, `[data, fator]`
- `proventos`: `[data-base, valor, pagamento, R ou A, período]`, os últimos 40 avisos
- `composicao`: reais por classe (`imoveis`, `papel`, `fii`, `outros`, `caixa`, `receber`); `passivo`, `obrigacoes`
- `imoveis`: `[nome, endereço, classe, área, vacância, inadimplência, parte da receita]`; `data_imoveis`
- `setores`: `[setor do inquilino, parte da receita]`
- `vencimentos`: receita por prazo de contrato (`ate12`, `de12a24`, `de24a36`, `acima36`, `indet`)
- `indexadores`: receita por índice de reajuste
- `carteira`: `[tipo, emissor, nome ou série, vencimento, valor]`, os 25 maiores; `n_carteira`
- `trimestres`: `[data, resultado financeiro, rendimentos declarados, receita de aluguel, resultado contábil]`
