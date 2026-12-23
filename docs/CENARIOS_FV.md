# Cenários FV para simulação

Os seis arquivos usam os equipamentos de demonstração presentes no projeto: 20 módulos de 610 Wp, inversor de 38,5 kW e a curva horária existente. Nos cenários 1, 2 e 4, a curva é escalada por 12 para manter a mesma demanda entre comparações.

| Cenário | Topologia e comportamento | Regime permanente | Transitório |
|---|---|---:|---:|
| 1 | FV + carga, conectado à rede, sem BESS | Sim | Sim |
| 2 | FV + BESS + carga, conectado à rede | Sim | Sim |
| 3 | FV + carga inicialmente conectadas; perda sustentada da rede em 2 s; inversor desliga por anti-ilhamento e a carga fica sem atendimento | Não representa operação ilhada sustentável | Sim |
| 4 | FV + BESS + carga + diesel, operação ilhada | Sim | Sim |
| 5 | FV com inversor grid-forming + carga prioritária; perda da rede em 2 s e manutenção da carga enquanto a potência FV disponível for suficiente | Não | Sim |
| 6 | FV com inversor grid-forming + cargas prioritária e não prioritária; corte de 7 kW às 1,5 s e ilhamento às 2 s; a carga prioritária permanece atendida | Não | Sim |

O cenário 3 foi mantido como referência do comportamento de anti-ilhamento. O inversor grid-following desliga ao perder a referência da rede, então o modelo registra a queda de tensão e o déficit.

Os cenários 5 e 6 usam um inversor que forma a rede isolada. No cenário 5, a FV sustenta a carga de 8 kW porque a potência FV calculada é suficiente no horizonte de 6 s. No cenário 6, a carga total de 15 kW é reduzida às cargas prioritárias de 8 kW, 0,5 s antes da abertura da rede. A FV disponível cobre essa carga prioritária.

Esse resultado é condicional à capacidade grid-forming do inversor e à potência FV disponível. A simulação mantém a potência FV constante durante os 6 s e usa resposta de primeira ordem; não valida estabilidade de controles em EMT trifásico, variação solar, operação noturna ou duração longa da ilha. Para operação real, confirme que o inversor suporta grid-forming em modo ilhado e que proteção, cargas e controles foram parametrizados.

## Regime permanente

    python -m microrredes regime-permanente --entrada Entradas/cenario_01_fv_carga.json
    python -m microrredes regime-permanente --entrada Entradas/cenario_02_fv_bess_carga.json
    python -m microrredes regime-permanente --entrada Entradas/cenario_04_fv_bess_carga_diesel.json

## Transitório

    python -m microrredes transitorio-bess-fv --entrada Entradas/cenario_01_fv_carga.json
    python -m microrredes transitorio-bess-fv --entrada Entradas/cenario_02_fv_bess_carga.json
    python -m microrredes transitorio-ilhamento-fv --entrada Entradas/cenario_03_fv_ilhamento.json
    python -m microrredes transitorio-bess-fv --entrada Entradas/cenario_04_fv_bess_carga_diesel.json
    python -m microrredes transitorio-ilhamento-fv --entrada Entradas/cenario_05_fv_ilha_mantida.json
    python -m microrredes transitorio-ilhamento-fv --entrada Entradas/cenario_06_fv_corte_previo_cargas_prioritarias.json

No cenário 6, o parâmetro de corte prévio também pode ser declarado como evento corte_carga. O corte precisa anteceder o evento ilhamento_fv.

## Economia dos cenários conectados

Para uma estimativa mensal de janeiro de 2026, simule as 744 horas do mês, escolha a tarifa ANEEL válida em 31/01/2026 e informe Equatorial GO, grupo A4 e ICMS de 19% como premissa tributária:

    python -m microrredes regime-permanente --entrada Entradas/cenario_01_fv_carga.json --periodo ano --ano 2026 --horas 744 --economia-rede --referencia-tarifaria 2026-01-31 --distribuidora "EQUATORIAL GO" --grupo A4 --icms 0.19 --saida resultados/cenario_01_economia_jan2026.json
    python -m microrredes regime-permanente --entrada Entradas/cenario_02_fv_bess_carga.json --periodo ano --ano 2026 --horas 744 --economia-rede --referencia-tarifaria 2026-01-31 --distribuidora "EQUATORIAL GO" --grupo A4 --icms 0.19 --saida resultados/cenario_02_economia_jan2026.json

O relatório executado fica em resultados/analise_economica_fv_jan2026.json. A tarifa usada tem vigência de 01/01/2026 a 21/10/2026. Os 19% são a alíquota modal de Goiás usada como premissa; ajuste conforme o enquadramento fiscal da unidade. O modelo aplica o gross-up do ICMS ao consumo, não à demanda. Os custos são estimativas operacionais: não incluem créditos SCEE, CAPEX, OPEX, encargos fixos nem feriados. O período de ponta padrão é 18:00-21:00 em dias de semana e pode ser alterado por --horario-ponta.

No cenário 2, o BESS usa primeiro o excedente FV no intervalo configurado. A recarga pela rede é permitida fora da ponta, mas sua janela preferencial é 08:00-17:00. Fora dessa janela, a rede só recarrega quando o SOC chega ao mínimo configurado. A descarga e a recarga pela rede não ocorrem ao mesmo tempo; o despacho de descarga tem prioridade. A carga pela rede fica bloqueada durante 18:00-21:00.

Para uma execução anual, uma única tarifa selecionada é aplicada a todas as horas do horizonte. Se houver mudança de vigência no ano, faça a análise por períodos tarifários para não aplicar a tarifa atual a meses anteriores.

## Resultado econômico simulado

Janeiro de 2026, 744 horas, tarifa Equatorial GO A4 vigente em 31/01/2026 e ICMS estimado de 19%. A economia compara cada caso com a mesma curva de carga sem FV/BESS.

| Cenário conectado | Importação da rede | Carga BESS | Descarga BESS | Economia Azul | Economia Verde |
|---|---:|---:|---:|---:|---:|
| 1 — FV + carga | 53.686,23 kWh | — | — | R$ 1.396,40 | R$ 1.159,55 |
| 2 — FV + BESS + carga | 53.917,60 kWh | 2.587,37 kWh | 2.356,00 kWh | R$ 2.137,01 | R$ 4.285,33 |

No cenário 2, o SOC passa de 70 kWh para 48 kWh no mês. A importação total de energia é 231,37 kWh maior que no cenário 1 por causa da recarga pela rede e das perdas do BESS; o custo estimado cai porque a recarga ocorre fora da ponta e a descarga reduz a importação nos horários de maior custo. O relatório completo e os componentes por posto tarifário estão em resultados/analise_economica_fv_jan2026.json.

